# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Mutation checks of a compiled component without a rebuild: a small shared library that is preloaded into the process and changes what one library function does.

The component under test is not edited and not recompiled; the shared library is made at run time in the scratch directory from the source text below, and the
repositories are never touched. A mutation (mutations.py) puts it in the LD_PRELOAD of the Media AF.
"""
import os
import subprocess

SHIMS = {
    # the Media AF leaves out the Payload Format Indicator property of the PUBLISH packet: the property that the notification code adds is not added
    'mqtt-no-payload-format': r'''
int mosquitto_property_add_byte(void **proplist, int identifier, unsigned char value) { (void)proplist; (void)identifier; (void)value; return 0; }
''',
    # the Media AF stops verifying the certificate of the broker (the second argument of mosquitto_tls_opts_set is cert_reqs: 1 verifies, 0 does not)
    'mqtt-no-verify': r'''
#include <dlfcn.h>
int mosquitto_tls_opts_set(void *mosq, int cert_reqs, const char *tls_version, const char *ciphers)
{
    int (*real)(void *, int, const char *, const char *) = dlsym(RTLD_NEXT, "mosquitto_tls_opts_set");
    (void)cert_reqs;
    return real(mosq, 0, tls_version, ciphers);
}
''',
    # the Media AF sends no ETag header: a header with this name is not put into a response (ogs_sbi_header_set expands to ogs_hash_set, which expands to ogs_hash_set_debug)
    'no-etag': r'''
#include <dlfcn.h>
#include <string.h>
void ogs_hash_set_debug(void *ht, const void *key, int klen, const void *val, const char *file_line)
{
    void (*real)(void *, const void *, int, const void *, const char *) = dlsym(RTLD_NEXT, "ogs_hash_set_debug");
    if (key && klen == 4 && !memcmp(key, "ETag", 4)) return;
    real(ht, key, klen, val, file_line);
}
''',
    # the Media AF sends no Cache-Control header (same function as above)
    'no-cache-control': r'''
#include <dlfcn.h>
#include <string.h>
void ogs_hash_set_debug(void *ht, const void *key, int klen, const void *val, const char *file_line)
{
    void (*real)(void *, const void *, int, const void *, const char *) = dlsym(RTLD_NEXT, "ogs_hash_set_debug");
    if (key && klen == 13 && !memcmp(key, "Cache-Control", 13)) return;
    real(ht, key, klen, val, file_line);
}
''',
    # the Media AF never sees a conditional request header: its lookup of a request header by name (a case-insensitive comparison of each header name with the wanted one)
    # does not match If-None-Match, If-Modified-Since or If-Match
    'ignore-conditionals': r'''
#include <dlfcn.h>
#include <string.h>
int strcasecmp(const char *a, const char *b)
{
    static int (*real)(const char *, const char *);
    if (!real) real = (int (*)(const char *, const char *))dlsym(RTLD_NEXT, "strcasecmp");
    if (b && (!real(b, "If-None-Match") || !real(b, "If-Match") || !real(b, "If-Modified-Since"))) return 1;
    return real(a, b);
}
''',
}


def build(name: str, directory: str) -> str:
    """compile the shim `name` into `directory`; returns the path of the shared library"""
    os.makedirs(directory, exist_ok=True)
    source = os.path.join(directory, name + '.c')
    library = os.path.join(directory, 'lib%s.so' % name)
    with open(source, 'w') as handle:
        handle.write(SHIMS[name])
    subprocess.run(['gcc', '-shared', '-fPIC', '-O1', '-o', library, source, '-ldl'], check=True, timeout=120, capture_output=True)
    return library
