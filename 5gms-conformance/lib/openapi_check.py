# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Validate HTTP requests and responses against the OpenAPI files of the 3GPP specifications.

The OpenAPI files come from a directory that holds the pinned versions (by default the cache of the 3gpp-fetch tool). Every body is
checked against the schema that the operation names for its media type, every header that the operation lists as required has to be
there, and an error status has to carry a ProblemDetails document. Nothing here knows the components under test.

The files are OpenAPI 3.0: `nullable` and the boolean form of `exclusiveMinimum` and `exclusiveMaximum` are rewritten when a file is
loaded so that the JSON Schema validator of the jsonschema package applies them as the OpenAPI document means them.
"""
import json
import os
import re
from typing import Dict, List, Optional, Tuple

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

BASE = 'file:///spec/'
HTTP_METHODS = ('get', 'put', 'post', 'delete', 'patch', 'head', 'options')


def _convert(node, mode):
    """OpenAPI 3.0 schema keywords to the ones of JSON Schema 2020-12, in place; returns the node

    mode is 'request' or 'response': a readOnly property is not required in a request and a writeOnly one is not required in a response
    (the meaning that OpenAPI 3.0 gives to the two keywords)
    """
    if isinstance(node, dict):
        for value in list(node.values()):
            _convert(value, mode)
        if isinstance(node.get('required'), list) and isinstance(node.get('properties'), dict):
            skipped = 'readOnly' if mode == 'request' else 'writeOnly'
            node['required'] = [name for name in node['required']
                                if not (isinstance(node['properties'].get(name), dict) and node['properties'][name].get(skipped) is True)]
            if not node['required']:
                del node['required']
        if node.get('nullable') is True and 'type' in node:
            kind = node['type']
            node['type'] = (kind if isinstance(kind, list) else [kind]) + ['null']
            if 'enum' in node and None not in node['enum']:
                node['enum'] = list(node['enum']) + [None]
        elif node.get('nullable') is True and '$ref' in node:
            ref = node.pop('$ref')
            node['anyOf'] = [{'$ref': ref}, {'type': 'null'}]
        if isinstance(node.get('exclusiveMinimum'), bool):
            if node['exclusiveMinimum'] and 'minimum' in node:
                node['exclusiveMinimum'] = node.pop('minimum')
            else:
                del node['exclusiveMinimum']
        if isinstance(node.get('exclusiveMaximum'), bool):
            if node['exclusiveMaximum'] and 'maximum' in node:
                node['exclusiveMaximum'] = node.pop('maximum')
            else:
                del node['exclusiveMaximum']
    elif isinstance(node, list):
        for value in node:
            _convert(value, mode)
    return node


def _escape(token: str) -> str:
    return token.replace('~', '~0').replace('/', '~1')


class Operation(object):
    def __init__(self, file: str, template: str, path: str, method: str):
        self.file, self.template, self.path, self.method = file, template, path, method
        self.pattern = re.compile('^' + re.sub(r'\\\{[^}]*\\\}', '[^/]+', re.escape(template)) + '/?$')
        self.pointer = '/paths/%s/%s' % (_escape(path), method)

    @property
    def name(self) -> str:
        return '%s %s (%s)' % (self.method.upper(), self.template, self.file)


class SpecSet(object):
    """All OpenAPI files of some directories, with the operations indexed by their API path"""

    def __init__(self, directories: List[str], operation_files: Optional[List[str]] = None):
        self.documents: Dict[str, dict] = {}
        self.registries: Dict[str, Registry] = {}
        for mode in ('request', 'response'):
            registry = Registry()
            for directory in directories:
                for name in sorted(os.listdir(directory)):
                    if not name.endswith('.yaml'):
                        continue
                    with open(os.path.join(directory, name)) as handle:
                        document = _convert(yaml.safe_load(handle), mode)
                    if mode == 'response':
                        self.documents[name] = document
                    registry = registry.with_resource(BASE + name, Resource.from_contents(document, default_specification=DRAFT202012))
            self.registries[mode] = registry
        self.operations: List[Operation] = []
        for name, document in self.documents.items():
            if operation_files is not None and name not in operation_files:
                continue
            roots = [re.sub(r'^\{apiRoot\}', '', server['url']).rstrip('/') for server in document.get('servers', [])]
            if not roots:
                continue
            for path, item in (document.get('paths') or {}).items():
                for method in HTTP_METHODS:
                    if method in item:
                        # the version segment is matched loosely: the files of one specification do not agree on it
                        template = re.sub(r'/v\d+$', '/{apiVersion}', roots[0]) + path
                        self.operations.append(Operation(name, template, path, method))

    def get(self, document_name: str, pointer: str):
        node = self.documents[document_name]
        for token in [t for t in pointer.split('/') if t]:
            node = node[token.replace('~1', '/').replace('~0', '~')]
        return node

    def deref(self, document_name: str, pointer: str):
        """(document, pointer, node) after following $ref (also to other files) until the node is a definition"""
        node = self.get(document_name, pointer)
        hops = 0
        while isinstance(node, dict) and '$ref' in node and hops < 20:
            file_part, _, target = node['$ref'].partition('#')
            document_name, pointer = file_part or document_name, target
            node = self.get(document_name, pointer)
            hops += 1
        return document_name, pointer, node

    def find(self, method: str, path: str) -> Optional[Operation]:
        """the operation of the method whose path template matches the path (without query)"""
        path = re.sub(r'/(v\d+)(?=/)', '/{apiVersion}', path.split('?')[0], count=1)
        for operation in self.operations:
            if operation.method == method.lower() and operation.pattern.match(path):
                return operation
        return None

    def problems(self, document_name: str, pointer: str, instance, mode: str) -> List[str]:
        """the violations of the schema at the pointer of the document by the instance"""
        validator = Draft202012Validator({'$ref': BASE + document_name + '#' + pointer}, registry=self.registries[mode])
        found = []
        for error in sorted(validator.iter_errors(instance), key=lambda e: [str(p) for p in e.absolute_path]):
            where = '/'.join(str(p) for p in error.absolute_path) or '(body)'
            found.append('%s: %s' % (where, error.message[:200]))
        return found


class Checker(object):
    """Checks exchanges against the operations of a SpecSet"""

    def __init__(self, specs: SpecSet):
        self.specs = specs

    @staticmethod
    def _media(content: dict, media_type: str) -> Optional[str]:
        bare = media_type.split(';')[0].strip()
        for candidate in (media_type, bare):
            if candidate in content:
                return candidate
        # a media range of the OpenAPI file ('*/*', 'application/*') covers every type that it contains
        if '/' in bare:
            for candidate in (bare.split('/')[0] + '/*', '*/*'):
                if candidate in content:
                    return candidate
        return None

    def check_request(self, method: str, path: str, content_type: Optional[str], body: bytes) -> List[str]:
        operation = self.specs.find(method, path)
        if operation is None:
            return ['no operation of the pinned OpenAPI files matches %s %s' % (method, path)]
        node = self.specs.get(operation.file, operation.pointer)
        if 'requestBody' not in node:
            return ['%s has no request body in the OpenAPI file, the request carries %d bytes' % (operation.name, len(body))] if body else []
        document, pointer, request_body = self.specs.deref(operation.file, operation.pointer + '/requestBody')
        content = request_body.get('content', {})
        if not body:
            return ['%s requires a request body' % operation.name] if request_body.get('required') else []
        media = self._media(content, content_type or '')
        if media is None:
            return ['%s: media type %r of the request is not one of %s' % (operation.name, content_type, sorted(content))]
        return self._body_problems(operation, document, pointer + '/content/' + _escape(media) + '/schema', media, body, 'request', 'request')

    def check_response(self, method: str, path: str, status: int, headers: Dict[str, str], body: bytes) -> List[str]:
        operation = self.specs.find(method, path)
        if operation is None:
            return ['no operation of the pinned OpenAPI files matches %s %s' % (method, path)]
        responses = self.specs.get(operation.file, operation.pointer).get('responses', {})
        key = str(status) if str(status) in responses else 'default'
        if key not in responses:
            return ['%s has no response for status %d' % (operation.name, status)]
        document, pointer, definition = self.specs.deref(operation.file, operation.pointer + '/responses/' + key)
        problems: List[str] = []
        lowered = {k.lower(): v for k, v in headers.items()}
        for header, spec in (definition.get('headers') or {}).items():
            _, _, resolved = self.specs.deref(document, pointer + '/headers/' + _escape(header))
            if resolved.get('required') and header.lower() not in lowered:
                problems.append('%s: the response header %s that the OpenAPI file requires for %d is missing' % (operation.name, header, status))
        if not body:
            return problems
        content = definition.get('content', {})
        if not content:
            return problems + ['%s: status %d has no response body in the OpenAPI file, the response carries %d bytes' % (operation.name, status, len(body))]
        media = self._media(content, lowered.get('content-type', ''))
        if media is None:
            return problems + ['%s: media type %r of the %d response is not one of %s' % (operation.name, lowered.get('content-type'), status, sorted(content))]
        return problems + self._body_problems(operation, document, pointer + '/content/' + _escape(media) + '/schema', media, body, 'response %d' % status, 'response')

    def _body_problems(self, operation: Operation, document: str, pointer: str, media: str, body: bytes, what: str, mode: str) -> List[str]:
        if 'json' in media:
            try:
                instance = json.loads(body.decode('utf-8'))
            except ValueError as err:
                return ['%s: the %s body is not JSON: %s' % (operation.name, what, err)]
        else:
            instance = body.decode('utf-8', 'replace')
        if self.specs.get(document, pointer) is None:
            return []
        return ['%s: %s does not conform: %s' % (operation.name, what, p) for p in self.specs.problems(document, pointer, instance, mode)]
