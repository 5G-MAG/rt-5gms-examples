# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Feature 15, Content Preparation Templates across M1, M3 and M4d.

The Media Application Provider (the m1-client command line) registers a Content Preparation Template at the Media AF and creates a Content Hosting Configuration with two
distribution configurations, one that refers to the template and one that does not. The Media AF gives the template to the Media AS over M3 before it gives it the configuration,
and a client then requests the Media Entry Point from both service locations: the content that the Origin ingests is processed as the template says for the one and is served as it
is for the other. The feature follows the replacement of the template (M1 update, M3 replacement, the new processing at M4d), the refusal to destroy a template that a
Content Hosting Configuration still refers to (at M1 and at M3), and the destruction of the template once the configuration is gone (the identifier cannot be created again). The
requests that the Media AF does not send (a template that exists, a replacement that changes nothing, a template that does not exist) are sent to the Media AS directly and
validated against the pinned OpenAPI file. Everything that the Media AF sends is read from the passive recorder in front of the M3 port of the Media AS.

The format of a Content Preparation Template is not specified (TS 26.512 clause 4.5.3.1), so the processing that this chain applies is the one that the Media AS implements, a list of text
replacements for the manifests and a license acquisition URL (see contentprocessing.py of the Media AS); the checks of the processing are marked as such.
"""
import json
import os
import time
import xml.etree.ElementTree as ElementTree
from xml.sax.saxutils import escape
from typing import Dict, List, Optional

TITLE = 'Feature 15: Content Preparation Templates (Provider, Media AF, Media AS, Origin, client)'
SPECIFICATIONS = {'TS 26.510': 'V19.2.0 (Content Preparation Template provisioning, clause 5.2.5; Content Hosting provisioning, clause 5.2.8)',
                  'TS 26.512': 'V19.3.0 (Content Preparation Templates at M3, clause 4.5.3; Content Hosting Configuration at M3, clause 4.5.4; M4d, clause 10)',
                  'TS 29.571': 'V19.8.0 (ProblemDetails, OpenAPI)'}
NOT_PROVEN = [
    'The format of a Content Preparation Template is not specified (clause 4.5.3.1 of TS 26.512, clause 8.5.3 of TS 26.510 leaves it to the MIME content type), so what the Media AS does with a template is an implementation choice: '
    'a list of text replacements applied to the manifests that it serves at M4d, and a license acquisition URL written where a manifest has the placeholder $LicenseUrl$. The checks of the processing prove that this chain does '
    'what its own format says (the expected text is computed from the template in the test, not read from the Media AS); no specification sentence says that a particular manifest has to change in a particular way.',
    'No packager, encoder, transcoder or DRM server is in the chain: the processing is the one of text, so the generation of segments, the encryption of media and the delivery of keys to a player are not proven. '
    'The Origin is the one of the chain (DASH, one video and one audio representation).',
    'The MIME content types that the Media AF understands are its own choice (clause 5.2.5.2 of TS 26.510): the Media AF of this chain understands the one of the Media AS used here and the one of the encoder configuration of CMMF. The refusal of a type '
    'that it does not understand (415) and the other refusals of the operations of clauses 5.2.5.2 and 5.2.5.4 of TS 26.510 (403, 500) are not exercised in this chain.',
    'The requests that the Media AF never makes in this chain (the creation of a template that exists, the replacement by an identical template, the replacement or destruction of a template that does not exist, the creation of a '
    'destroyed identifier) are sent to the Media AS by the test, as the Media AF would; the answers are checked, and so is what they leave behind.',
    'Clause 4.5.3.4 of TS 26.512 says that the retrieval of one template at M3 is not permitted but not by which status, so the feature records the answer and checks only that the template is not returned.',
    'Content Preparation Templates of a Content Publishing Configuration (uplink), the encoder configuration media type of CMMF, M10 and the pull of content from another Media AS are outside this feature, as are RTC, eMBMS, data collection and 5MBS delivery.',
    'The Media AS is reached at the default addresses of the chain by curl: the canonical domain name of the distribution is connected to the Media AS by the client, the DNS service of the 5G System is not in the chain. M1 and M3 run without OAuth 2.0.',
]

ORG = 'org.example.preparation'
APP_ID = 'conformance.preparation'
PLAIN, PROCESSED = 'dist.plain', 'dist.processed'
ENTRY = 'manifest.mpd'
ENTRY_TYPE = 'application/dash+xml'
TEMPLATE_TYPE = 'application/vnd.5gmag.content-processing+json'
LICENSE_URL = 'https://license.example.org/acquire?id=7&scheme=dash'
M3_BASE = '/3gpp-mas-configuration/v1'
TEMPLATES = M3_BASE + '/content-preparation-templates'
FIRST_VERSION = {'replacements': [{'find': 'minBufferTime="PT4.0S"', 'replace': 'minBufferTime="PT6.0S"'},
                                  {'find': '<ProgramInformation>', 'replace': '<ProgramInformation moreInformationURL="$LicenseUrl$">'}], 'licenseUrl': LICENSE_URL}
SECOND_VERSION = {'replacements': [{'find': 'minBufferTime="PT4.0S"', 'replace': 'minBufferTime="PT9.0S"'},
                                   {'find': '<ProgramInformation>', 'replace': '<ProgramInformation moreInformationURL="$LicenseUrl$">'}], 'licenseUrl': LICENSE_URL}
CANONICAL = lambda distribution, service: '%s.%s.ms.as.3gppservices.org' % (distribution.replace('.', '-'), service.replace('.', '-'))


def processed(original: str, template: Dict[str, object]) -> str:
    """what the processing of the template makes of a manifest, computed here from the template (the replacements in order, then the URL where the placeholder is)"""
    text = original
    for entry in template['replacements']:
        text = text.replace(entry['find'], entry['replace'])
    if 'licenseUrl' in template:
        text = text.replace('$LicenseUrl$', escape(str(template['licenseUrl']), {'"': '&quot;'}))
    return text


def build(run, world):
    import stack
    from observe import M1_ROOT
    state: Dict[str, object] = {}
    chain = world.chain
    work = world.work
    wait_factor = float(os.environ.get('E2E_WAIT_FACTOR', '1') or 1)

    def cli(label, *arguments):
        return world.m1_cli(label, *arguments)

    def conformance(label: str, exchanges, key: str):
        problems = world.conformance_problems(exchanges)
        run.check(key, '%s: every request and response body conforms to the pinned OpenAPI files (%d exchanges)' % (label, len(exchanges)), not problems, '; '.join(problems[:4]))

    def write_json(name: str, document) -> str:
        path = os.path.join(work, name)
        with open(path, 'w') as handle:
            json.dump(document, handle)
        return path

    def origin_manifest() -> str:
        with open(os.path.join(chain.origin_out, ENTRY), 'rb') as handle:
            return handle.read().decode()

    def chunk(name: str) -> bytes:
        with open(os.path.join(chain.origin_out, name), 'rb') as handle:
            return handle.read()

    def m3_path(call) -> str:
        return call.path.split('?')[0]

    def template_calls(calls, method: Optional[str] = None, identifier: Optional[str] = None):
        """what the Media AF sent about the Content Preparation Templates of the Media AS: the collection and one template below it"""
        found = []
        for call in calls:
            path = m3_path(call).rstrip('/')
            if path == TEMPLATES or (path.startswith(TEMPLATES + '/') and (identifier is None or path == TEMPLATES + '/' + identifier)):
                if method is None or call.method == method:
                    found.append(call)
        return found

    def as_m3(label: str, method: str, path: str, body: Optional[bytes] = None, content_type: Optional[str] = None):
        """a request that the test sends to the M3 port of the Media AS itself (the Media AF does not make it here); the exchange is validated against the OpenAPI file of M3"""
        headers = {'Content-Type': content_type} if content_type else {}
        return world.http(label, method, 'http://%s:%d%s%s' % (stack.AS_HOST, stack.AS_M3_PORT, M3_BASE, path), headers, body, actor='as-state')

    def is_problem(exchange, status: int) -> bool:
        try:
            body = json.loads(exchange.resp_body.decode()) if exchange.resp_body else None
        except ValueError:
            body = None
        return exchange.status == status and exchange.content_type == 'application/problem+json' and isinstance(body, dict) and body.get('status', status) == status

    def manifest_of(base: str):
        return world.m4(base + ENTRY)

    def wait_manifest(base: str, wanted: str, seconds: float = 30.0):
        """the manifest of a service location once it is what is wanted, or what it still is when the time is up (the Media AS reloads its web proxy after a change)"""
        deadline = time.time() + seconds * wait_factor
        while True:
            got = manifest_of(base)
            if got.resp_body.decode('utf-8', 'replace') == wanted or time.time() >= deadline:
                return got
            time.sleep(0.5)

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('provision', 'The Provider registers a Content Preparation Template at M1, and the Media AF provisions it at the Media AS over M3 with the bytes and the media type that it was given',
              '5.2.5.1 to 5.2.5.3, 8.5 of TS 26.510; 4.5.3.1 to 4.5.3.4 of TS 26.512')
    def step_provision(run):
        created_session = cli('create a Provisioning Session', 'provisioning', 'create', world.m1_address, ORG, APP_ID)
        run.equal('p.session', 'the Provider creates a Provisioning Session', (0, 201), (created_session.code, created_session.last.status))
        session = created_session.last.json().get('provisioningSessionId', '')
        state['session'] = session
        world.warm_session = session
        mark = len(world.m3_calls())
        path = write_json('template-1.json', FIRST_VERSION)
        sent = open(path, 'rb').read()
        state['template_bytes'] = sent
        created = cli('register the template', 'preparation', 'create', world.m1_address, session, path, '-t', TEMPLATE_TYPE)
        post = created.last
        identifier = post.location_id()
        state['template'] = identifier
        run.equal('p.create.exit', 'the Provider registers a Content Preparation Template and the command line reports its identifier', (0, True), (created.code, bool(identifier) and ('content_preparation_template_id=' + identifier) in created.out))
        run.check('p.create.request', 'the Provider uses POST at the Content Preparation Templates collection of the Provisioning Session, with the template as the body and its MIME content type in Content-Type',
                  post.method == 'POST' and post.path.split('?')[0] == '%s/provisioning-sessions/%s/content-preparation-templates' % (M1_ROOT, session)
                  and post.req_headers.get('content-type', '').split(';')[0] == TEMPLATE_TYPE and post.req_body == sent, post.describe() + ' ' + post.req_headers.get('content-type', ''))
        run.equal('p.create.status', 'upon successful creation the Media AF responds with 201 (Created)', 201, post.status)
        run.check('p.create.location', 'the URL of the newly created resource, including its resource identifier, is provided as the value of the Location header',
                  bool(identifier) and post.resp_headers.get('location', '').rstrip('/').endswith('/provisioning-sessions/%s/content-preparation-templates/%s' % (session, identifier)), str(post.resp_headers.get('location')))
        run.check('p.create.body', 'the response message body is a representation of the current state of the Content Preparation Template resource: the template that the Provider sent',
                  post.resp_body == sent, 'body %r' % post.resp_body[:120])
        shown = cli('retrieve the template', 'preparation', 'show', world.m1_address, session, identifier)
        run.equal('p.show.status', 'the retrieval of the template is answered with 200 (OK)', (0, 200), (shown.code, shown.last.status))
        run.equal('p.show.type', 'the Content-Type response header has the value that was supplied when the Content Preparation Template resource was created', TEMPLATE_TYPE, shown.last.content_type)
        run.equal('p.show.body', 'the retrieval provides a representation of the requested resource: the template that was registered', sent, shown.last.resp_body)
        # the Media AS: what the Media AF sent over M3 (the recorder at M3 saw the bytes of the request and of the answer)
        calls = world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).startswith(TEMPLATES + '/') for c in found[mark:]))[mark:]
        creates = template_calls(calls, 'POST', identifier)
        run.check('p.m3.create', 'the Media AF creates the template at the Media AS with POST, nominating the resource identifier in the request URL, and the Media AS answers 201 (Created) with an empty body',
                  len(creates) == 1 and creates[0].status == 201 and creates[0].resp_body == b'', str([(c.method, m3_path(c), c.status) for c in calls]))
        first = creates[0] if creates else None
        run.check('p.m3.body', 'a representation of the resource is provided as the request body: the Media AF gives the Media AS the bytes and the MIME content type that the Provider registered, unchanged',
                  first is not None and first.req_body == sent and first.req_headers.get('content-type', '').split(';')[0] == TEMPLATE_TYPE,
                  'body %r, type %r' % (first.req_body[:80] if first else None, first.req_headers.get('content-type') if first else None))
        collections = template_calls(world.m3_calls(), 'GET')
        run.check('p.m3.enumerate', 'the Media AF determines the configuration state of the Content Preparation Templates collection of the Media AS with GET on the collection, answered 200 (OK) with a JSON array',
                  any(c.status == 200 and isinstance(json.loads(c.resp_body.decode() or 'null'), list) for c in collections), str([(c.method, m3_path(c), c.status) for c in collections]))
        listed = as_m3('the collection at the Media AS', 'GET', '/content-preparation-templates')
        run.check('p.m3.list', 'the Media AS returns a JSON array of the resource identifiers of its Content Preparation Templates, and it holds the template that was created',
                  listed.status == 200 and identifier in listed.json(), listed.describe() + ' ' + listed.text[:120])
        one = as_m3('one template at the Media AS', 'GET', '/content-preparation-templates/%s' % identifier)
        run.check('p.m3.retrieve', 'the retrieval of an individual template is not permitted at M3: the Media AS does not return the template',
                  one.status >= 400 and one.resp_body != sent, one.describe() + ' ' + one.text[:80])
        run.note('the status that the Media AS gives to the retrieval of one template at M3 (the text says only that it is not permitted)', one.describe())
        conformance('Content Preparation Template', created.exchanges + shown.exchanges + [listed, one] + calls, 'p.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('hosting', 'The Provider creates a Content Hosting Configuration with a distribution that refers to the template and one that does not; the Media AF gives the template to the Media AS first',
              '5.2.8.2, 8.8.3.1 of TS 26.510; 4.5.3.3, 4.5.4.3 of TS 26.512', requires=['provision'])
    def step_hosting(run):
        session = state['session']
        identifier = state['template']
        document = {
            'name': 'Conformance content',
            'ingestConfiguration': {'mode': 'PULL', 'protocol': 'urn:3gpp:5gms:content-protocol:http-pull', 'baseURL': 'http://%s:%d/chan/' % ('127.0.0.51', 3344)},
            'distributionConfigurations': [
                {'distributionId': PLAIN, 'entryPoint': {'relativePath': ENTRY, 'contentType': ENTRY_TYPE},
                 'cachingConfigurations': [{'urlPatternFilter': '.*', 'cachingDirectives': {'noCache': False, 'maxAge': 600}}]},
                {'distributionId': PROCESSED, 'contentPreparationTemplateId': identifier, 'entryPoint': {'relativePath': ENTRY, 'contentType': ENTRY_TYPE},
                 'cachingConfigurations': [{'urlPatternFilter': '.*', 'cachingDirectives': {'noCache': False, 'maxAge': 600}}]},
            ],
        }
        path = write_json('hosting-create.json', document)
        mark = len(world.m3_calls())
        created = cli('create the Content Hosting Configuration', 'hosting', 'create', world.m1_address, session, path)
        post = created.last
        run.equal('h.create.status', 'the Provider creates the Content Hosting Configuration that refers to the template (201)', (0, 201), (created.code, post.status))
        distributions = {d.get('distributionId'): d for d in (post.json() if post.resp_body else {}).get('distributionConfigurations', [])}
        run.check('h.create.reference', 'the Content Hosting Configuration as the Media AF returns it refers to the template in the distribution configuration that the Provider gave it, and only there',
                  distributions.get(PROCESSED, {}).get('contentPreparationTemplateId') == identifier and 'contentPreparationTemplateId' not in distributions.get(PLAIN, {}), str(distributions)[:300])
        state['plain_base'] = distributions.get(PLAIN, {}).get('baseURL', '')
        state['processed_base'] = distributions.get(PROCESSED, {}).get('baseURL', '')
        calls = world.wait_m3(lambda found: any(c.method == 'POST' and m3_path(c).endswith('/active') for c in found[mark:]))[mark:]
        chc_calls = [c for c in calls if c.method == 'POST' and m3_path(c).startswith(M3_BASE + '/content-hosting-configurations/') and not m3_path(c).endswith('/active')]
        run.check('h.m3.create', 'the Media AS confirms the provisioning of the Content Hosting Configuration to the Media AF: the creation is answered 201 (Created) and the configuration is activated',
                  len(chc_calls) == 1 and chc_calls[0].status == 201 and any(c.method == 'POST' and m3_path(c).endswith('/active') and c.status in (202, 204) for c in calls),
                  str([(c.method, m3_path(c), c.status) for c in calls]))
        sent = json.loads(chc_calls[0].req_body.decode()) if chc_calls and chc_calls[0].req_body else {}
        held = {d.get('distributionId'): d for d in sent.get('distributionConfigurations', [])}
        run.check('h.m3.reference', 'the Content Hosting Configuration that the Media AS receives refers to the template by the identifier that the Media AF nominated for it, in the distribution configuration of the Provider and only there',
                  held.get(PROCESSED, {}).get('contentPreparationTemplateId') == identifier and 'contentPreparationTemplateId' not in held.get(PLAIN, {}), str(held)[:300])
        known = world.m3_calls()
        template_index = next((i for i, c in enumerate(known) if c.method == 'POST' and m3_path(c) == TEMPLATES + '/' + identifier), 99)
        chc_index = next((i for i, c in enumerate(known) if chc_calls and c.method == 'POST' and m3_path(c) == m3_path(chc_calls[0])), -1)
        run.check('h.m3.order', 'the Media AF provisions the template at the Media AS before the Content Hosting Configuration that refers to it',
                  0 <= template_index < chc_index, 'template at %s, configuration at %s' % (template_index, chc_index))
        conformance('Content Hosting Configuration with a template', created.exchanges + calls, 'h.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('serve', 'A client requests the Media Entry Point: the Media AS serves the ingested manifest as the template says at the distribution that refers to it, and as it is at the other',
              '4.5.3.1, 10 of TS 26.512; 5.2.5.1 of TS 26.510; 5.2.2 of TS 26.501', requires=['hosting'])
    def step_serve(run):
        original = origin_manifest()
        template = FIRST_VERSION
        before = len(world.origin_requests())
        plain = manifest_of(state['plain_base'])
        run.check('s.plain', 'the distribution configuration that refers to no template serves the media that the Origin gave, unchanged', plain.status == 200 and plain.resp_body.decode() == original, plain.describe())
        pulled = world.origin_requests()[before:]
        run.check('s.plain.pull', 'if the Media AS does not already have a copy of the requested media cached it fetches the media from the Application Provider: the Origin sees one request for the manifest',
                  pulled == [('GET', '/chan/' + ENTRY, 200)], str(pulled))
        before = len(world.origin_requests())
        got = manifest_of(state['processed_base'])
        text = got.resp_body.decode('utf-8', 'replace')
        run.check('s.processed', 'the Media AS serves the ingested media after the media processing that the Content Preparation Template of the distribution configuration describes: the manifest is the Origin manifest with the template applied (computed here from the template)',
                  got.status == 200 and text == processed(original, template) and text != original, got.describe() + ' ' + text[:160])
        pulled = world.origin_requests()[before:]
        run.check('s.processed.pull', 'the media that the Media AS processes is the ingested media: the Origin sees one request for the manifest and the processed text never goes to it',
                  pulled == [('GET', '/chan/' + ENTRY, 200)], str(pulled))
        lines_before = original.splitlines()
        lines_after = text.splitlines()
        removed = [l for l in lines_before if l not in lines_after]
        added = [l for l in lines_after if l not in lines_before]
        run.check('s.processed.only', 'the processing changes what the template describes and nothing else: two lines differ and every other line of the manifest is the one of the Origin',
                  len(lines_before) == len(lines_after) and len(removed) == 2 and len(added) == 2, 'removed %s, added %s' % (removed, added))
        run.equal('s.processed.type', 'the processed Media Entry Point is served with the MIME content type that the distribution configuration indicates', ENTRY_TYPE, got.content_type)
        length = got.resp_headers.get('content-length')
        run.check('s.processed.length', 'the length that the Media AS announces is the length of the processed manifest, not that of the ingested one',
                  length is None or int(length) == len(got.resp_body), 'Content-Length %s, body %d bytes' % (length, len(got.resp_body)))
        try:
            root = ElementTree.fromstring(got.resp_body)
            attribute = root.find('{urn:mpeg:dash:schema:mpd:2011}ProgramInformation').attrib.get('moreInformationURL')
        except (ElementTree.ParseError, AttributeError) as err:
            root, attribute = None, 'not XML: %s' % err
        run.check('s.license', 'the URL of the license server that the template carries is written into the manifest where it has the placeholder, in a way that keeps it well-formed XML (the processed manifest parses and the attribute holds the URL)',
                  root is not None and attribute == LICENSE_URL and 'minBufferTime="PT6.0S"' in text, str(attribute))
        again = manifest_of(state['processed_base'])
        run.check('s.processed.cached', 'the processed manifest is served again from the cache with the same bytes: the Origin is asked once',
                  again.resp_body == got.resp_body and len(world.origin_requests()[before:]) == 1, again.describe())
        names = ['init-stream0.m4s', 'chunk-stream0-00001.m4s', 'init-stream1.m4s', 'chunk-stream1-00001.m4s']
        results = {}
        for name in names:
            there = world.m4(state['processed_base'] + name)
            results[name] = (there.status, there.resp_body == chunk(name))
        run.check('s.segments', 'the segments that the manifest names are served through the distribution that refers to the template with the bytes of the Origin: the processing applies to manifests only',
                  all(status == 200 and same for status, same in results.values()), str(results))
        conformance('the Content Preparation Template at M3', world.m3_calls(), 's.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('update', 'The Provider replaces the template at M1: the Media AF replaces it at the Media AS over M3 and the client is served with the new processing; a replacement that changes nothing is a no-op',
              '5.2.5.4 of TS 26.510; 4.5.3.5 of TS 26.512', requires=['serve'])
    def step_update(run):
        session = state['session']
        identifier = state['template']
        original = origin_manifest()
        mark = len(world.m3_calls())
        path = write_json('template-2.json', SECOND_VERSION)
        sent = open(path, 'rb').read()
        state['template_bytes'] = sent
        updated = cli('replace the template', 'preparation', 'update', world.m1_address, session, identifier, path, '-t', TEMPLATE_TYPE)
        put = updated.last
        run.check('u.request', 'the Provider uses PUT at the template with the replacement as the body of the request',
                  put.method in ('PUT', 'PATCH') and put.path.split('?')[0].endswith('/content-preparation-templates/' + identifier) and put.req_body == sent, put.describe())
        run.equal('u.status', 'the operation is successful and results in a change: the Media AF returns 200 (OK) and a representation of the current state of the resource in the body', (0, 200, sent), (updated.code, put.status, put.resp_body))
        calls = world.wait_m3(lambda found: any(c.method == 'PUT' and m3_path(c) == TEMPLATES + '/' + identifier for c in found[mark:]))[mark:]
        puts = template_calls(calls, 'PUT', identifier)
        run.check('u.m3.put', 'the Media AF replaces the template at the Media AS with PUT, the replacement as the request body, and the Media AS answers 200 (OK) with an empty response body',
                  len(puts) == 1 and puts[0].req_body == sent and puts[0].req_headers.get('content-type', '').split(';')[0] == TEMPLATE_TYPE and puts[0].status == 200 and puts[0].resp_body == b'',
                  str([(c.method, m3_path(c), c.status) for c in calls]))
        got = wait_manifest(state['processed_base'], processed(original, SECOND_VERSION))
        run.check('u.served', 'the distribution configuration that refers to the template is served with the processing of the replacement from then on (computed here from the replacement)',
                  got.resp_body.decode('utf-8', 'replace') == processed(original, SECOND_VERSION) and 'PT9.0S' in got.resp_body.decode('utf-8', 'replace'), got.describe() + ' ' + got.resp_body.decode('utf-8', 'replace')[:200])
        plain = manifest_of(state['plain_base'])
        run.check('u.plain', 'the distribution configuration that refers to no template is not affected by the replacement', plain.resp_body.decode() == original, plain.describe())
        shown = cli('retrieve the template', 'preparation', 'show', world.m1_address, session, identifier)
        run.check('u.show', 'the Media AF holds the replacement: the retrieval returns it with the MIME content type of the creation', shown.last.resp_body == sent and shown.last.content_type == TEMPLATE_TYPE, shown.last.describe())
        mark = len(world.m3_calls())
        same = cli('replace the template with itself', 'preparation', 'update', world.m1_address, session, identifier, path, '-t', TEMPLATE_TYPE)
        run.equal('u.noop', 'the request is acceptable but results in no change: a 204 (No Content) response with an empty body is returned', (0, 204, b''), (same.code, same.last.status, same.last.resp_body))
        run.note('what the Media AF sends to the Media AS for a replacement that changes nothing', str([(c.method, m3_path(c), c.status) for c in template_calls(world.m3_calls()[mark:], None, identifier)]))
        conformance('the replacement of a template', updated.exchanges + shown.exchanges + same.exchanges + calls, 'u.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('references', 'A template that a Content Hosting Configuration refers to cannot be destroyed (at M1 and at M3), and the operations that the Media AF does not make are answered as specified',
              '5.2.5.5 of TS 26.510; 4.5.3.3, 4.5.3.5, 4.5.3.6 of TS 26.512', requires=['update'])
    def step_references(run):
        session = state['session']
        identifier = state['template']
        original = origin_manifest()
        current = state['template_bytes']
        refused = cli('destroy the template that is referenced', 'preparation', 'delete', world.m1_address, session, identifier)
        run.check('r.m1.conflict', 'the destruction of a template that a Content Hosting Configuration still refers to fails with 409 (Conflict) and an error message body',
                  refused.code != 0 and is_problem(refused.last, 409), refused.last.describe() + ' ' + refused.last.text[:120])
        direct = as_m3('destroy the referenced template at the Media AS', 'DELETE', '/content-preparation-templates/%s' % identifier)
        run.check('r.m3.conflict', 'the Media AS answers 409 (Conflict) with a ProblemDetails body to the destruction of a template that a Content Hosting Configuration refers to', is_problem(direct, 409), direct.describe() + ' ' + direct.text[:120])
        listed = as_m3('the collection at the Media AS', 'GET', '/content-preparation-templates')
        got = manifest_of(state['processed_base'])
        run.check('r.kept', 'the refused destruction leaves the template where it was: the Media AS still lists it and still serves the processed manifest',
                  listed.status == 200 and identifier in listed.json() and got.resp_body.decode('utf-8', 'replace') == processed(original, SECOND_VERSION), got.describe())
        exists = as_m3('create the template again at the Media AS', 'POST', '/content-preparation-templates/%s' % identifier, current, TEMPLATE_TYPE)
        run.check('r.exists', 'a Content Preparation Template resource already exists at the request URL: the Media AS answers 409 (Conflict) with a ProblemDetails body', is_problem(exists, 409), exists.describe() + ' ' + exists.text[:120])
        identical = as_m3('replace the template with itself at the Media AS', 'PUT', '/content-preparation-templates/%s' % identifier, current, TEMPLATE_TYPE)
        run.check('r.noop', 'the replacement is identical to the current resource representation: the Media AS answers 204 (No Content) with an empty response body to indicate a no-op',
                  identical.status == 204 and identical.resp_body == b'', identical.describe() + ' ' + identical.text[:80])
        missing_put = as_m3('replace a template that never existed', 'PUT', '/content-preparation-templates/never-existed', current, TEMPLATE_TYPE)
        run.check('r.missing.put', 'no resource exists at the request URL of a replacement: the Media AS answers 404 (Not Found) with a ProblemDetails body', is_problem(missing_put, 404), missing_put.describe() + ' ' + missing_put.text[:120])
        missing_delete = as_m3('destroy a template that never existed', 'DELETE', '/content-preparation-templates/never-existed')
        run.check('r.missing.delete', 'no resource exists at the request URL of a destruction: the Media AS answers 404 (Not Found) with a ProblemDetails body', is_problem(missing_delete, 404), missing_delete.describe() + ' ' + missing_delete.text[:120])
        conformance('the refusals at the Media AS', [direct, listed, exists, identical, missing_put, missing_delete] + refused.exchanges, 'r.openapi')

    # ------------------------------------------------------------------------------------------------------------------------------------
    @run.step('destroy', 'The Provider destroys the Content Hosting Configuration and then the template: the Media AF destroys them at the Media AS in that order, and the identifier of the template cannot be created again',
              '5.2.5.5 of TS 26.510; 4.5.3.3, 4.5.3.5, 4.5.3.6 of TS 26.512', requires=['references'])
    def step_destroy(run):
        session = state['session']
        identifier = state['template']
        current = state['template_bytes']
        mark = len(world.m3_calls())
        hosting = cli('destroy the Content Hosting Configuration', 'hosting', 'delete', world.m1_address, session)
        run.equal('x.hosting', 'the Provider destroys the Content Hosting Configuration that referred to the template', 0, hosting.code)
        world.wait_m3(lambda found: any(c.method == 'DELETE' and m3_path(c).startswith(M3_BASE + '/content-hosting-configurations/') for c in found[mark:]))
        destroyed = cli('destroy the template', 'preparation', 'delete', world.m1_address, session, identifier)
        run.equal('x.m1', 'if the operation is successful the Media AF returns 204 (No Content) with an empty message body', (0, 204, b''), (destroyed.code, destroyed.last.status, destroyed.last.resp_body))
        calls = world.wait_m3(lambda found: any(c.method == 'DELETE' and m3_path(c) == TEMPLATES + '/' + identifier for c in found[mark:]))[mark:]
        deletes = template_calls(calls, 'DELETE', identifier)
        run.check('x.m3.delete', 'the Media AF destroys the template at the Media AS with DELETE and an empty request body, and the Media AS answers 204 (No Content) with an empty response body',
                  len(deletes) == 1 and deletes[0].status == 204 and deletes[0].resp_body == b'' and deletes[0].req_body == b'', str([(c.method, m3_path(c), c.status) for c in calls]))
        chc_index = next((i for i, c in enumerate(calls) if c.method == 'DELETE' and m3_path(c).startswith(M3_BASE + '/content-hosting-configurations/')), 99)
        template_index = next((i for i, c in enumerate(calls) if deletes and c is deletes[0]), -1)
        run.check('x.m3.order', 'the Media AF destroys the Content Hosting Configuration at the Media AS before the template that it refers to (the Media AS refuses the other order)',
                  0 <= chc_index < template_index, 'configuration at %s, template at %s' % (chc_index, template_index))
        listed = as_m3('the collection at the Media AS', 'GET', '/content-preparation-templates')
        run.check('x.m3.list', 'the destroyed template is no longer in the collection of the Media AS', listed.status == 200 and identifier not in listed.json(), listed.describe() + ' ' + listed.text[:120])
        again = as_m3('destroy the destroyed template', 'DELETE', '/content-preparation-templates/%s' % identifier)
        run.check('x.gone.delete', 'a resource that was destroyed with this procedure: the Media AS answers 410 (Gone) with a ProblemDetails body', is_problem(again, 410), again.describe() + ' ' + again.text[:120])
        recreated = as_m3('create the destroyed identifier again', 'POST', '/content-preparation-templates/%s' % identifier, current, TEMPLATE_TYPE)
        run.check('x.gone.post', 'a Content Preparation Template resource previously existed at the request URL and was destroyed: the Media AS answers 410 (Gone) with a ProblemDetails body, and the identifier is not created again',
                  is_problem(recreated, 410), recreated.describe() + ' ' + recreated.text[:120])
        replaced = as_m3('replace the destroyed template', 'PUT', '/content-preparation-templates/%s' % identifier, current, TEMPLATE_TYPE)
        run.check('x.gone.put', 'the replacement of a template that was destroyed is answered 410 (Gone) with a ProblemDetails body', is_problem(replaced, 410), replaced.describe() + ' ' + replaced.text[:120])
        after = as_m3('the collection at the Media AS', 'GET', '/content-preparation-templates')
        run.check('x.gone.list', 'the refused creation left nothing behind: the destroyed identifier is still not in the collection', after.status == 200 and identifier not in after.json(), after.describe() + ' ' + after.text[:120])
        gone = cli('retrieve the destroyed template', 'preparation', 'show', world.m1_address, session, identifier)
        run.note('what the Media AF answers at M1 to the retrieval of a destroyed template (the text is silent)', gone.last.describe())
        conformance('the destruction of a template', hosting.exchanges + destroyed.exchanges + [listed, again, recreated, replaced, after] + calls, 'x.openapi')
