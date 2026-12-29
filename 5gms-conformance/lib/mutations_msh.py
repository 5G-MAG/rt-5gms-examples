# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Mutation checks of feature 9: the Media Session Handler (and the Media AF) made wrong on purpose, and a check of the feature has to fail.

The Media Session Handler is copied into the scratch directory of the run (without .git, build and .gradle) and one statement of the copy is changed;
the original is never touched. The run then compiles the copy and runs the test class of the copy, so each of these mutations costs a Gradle build.
lib/mutations.py registers them (register()); they are run by `run.sh --feature features/09-session-handler-m5 --mutations`.
"""
import os
import shutil
from typing import Callable, Dict

FEATURE = '09-session-handler-m5'
MAIN = os.path.join('library', 'src', 'main', 'java', 'com', 'fivegmag', 'a5gmsmediasessionhandler')
COPY_IGNORE = shutil.ignore_patterns('.git', 'build', '.gradle', '*.class', '__pycache__')


def _msh_copy(config, work: str, name: str) -> str:
    import jvm_client
    target = os.path.join(work, 'mutant', name)
    shutil.copytree(jvm_client.msh_dir(config), target, ignore=COPY_IGNORE)
    config.msh_dir = target
    return target


def _source_edit(name: str, relative: str, old: str, new: str) -> Callable:
    def prepare(config, work: str) -> None:
        path = os.path.join(_msh_copy(config, work, name), MAIN, relative)
        with open(path) as handle:
            text = handle.read()
        if old not in text:
            raise RuntimeError('the mutation does not apply any more: %r is not in %s' % (old, relative))
        with open(path, 'w') as handle:
            handle.write(text.replace(old, new, 1))
    return prepare


def _af_cannot_keep_reports(config, work: str) -> None:
    import mutations
    mutations.af_cannot_keep_reports(config, work)


def register(table: Dict, mutation_class) -> None:
    def add(name, component, how, steps, expect, prepare):
        table[name] = mutation_class(name, component, how, steps, expect, prepare, FEATURE)

    add('sh-consumption-interval-doubled', 'Media Session Handler',
        'the interval timer of consumption reporting counts twice the reportingInterval of the configuration (copy of the Media Session Handler, `times(1000)` changed to `times(2000)` in ConsumptionReportingController)',
        ['consumption'], ['c.interval', 'c.reset'],
        _source_edit('sh-consumption-interval-doubled', os.path.join('controller', 'ConsumptionReportingController.kt'),
                     '(clientConsumptionReportingConfiguration.reportingInterval ?: return).times(1000).toLong()',
                     '(clientConsumptionReportingConfiguration.reportingInterval ?: return).times(2000).toLong()'))
    add('sh-reports-to-the-m5-address', 'Media Session Handler',
        'consumption reports go to the address of M5 that the application gave and not to the address in the serverAddresses of the Service Access Information (copy of the Media Session Handler, the base URL of the consumption reporting client replaced in ConsumptionReportingController)',
        ['consumption'], ['c.post.where'],
        _source_edit('sh-reports-to-the-m5-address', os.path.join('controller', 'ConsumptionReportingController.kt'),
                     'serverAddress?.let { retrofitBuilder.baseUrl(it).build()',
                     'serverAddress?.let { retrofitBuilder.baseUrl(clientsSessionData[clientId]?.serviceAccessInformationSessionData?.m5BaseUrl ?: it).build()'))
    add('sh-recheck-without-condition', 'Media Session Handler',
        'the check for updated Service Access Information does not cite the entity tag of its copy under If-None-Match (copy of the Media Session Handler, the header name changed in IServiceAccessInformationApi)',
        ['session'], ['s.recheck'],
        _source_edit('sh-recheck-without-condition', os.path.join('network', 'IServiceAccessInformationApi.kt'),
                     '@Header("If-None-Match") ifNoneMatch: String?', '@Header("X-None-Match") ifNoneMatch: String?'))
    add('sh-no-session-citation', 'Media Session Handler',
        'the requests at M5 do not carry the CMCD-Session header with the media delivery session identifier (copy of the Media Session Handler, SessionCitingCallFactory sends the request as it is)',
        ['session'], ['s.cite'],
        _source_edit('sh-no-session-citation', os.path.join('network', 'SessionCitation.kt'),
                     'return delegate.newCall(request.newBuilder().header(SessionIdentifierHeader.NAME, SessionIdentifierHeader.value(id)).build())',
                     'return delegate.newCall(request)'))
    add('sh-metrics-before-the-offset', 'Media Session Handler',
        'the metrics reporting window is open from the start of the session, whatever the reportingStartOffset (copy of the Media Session Handler, ReportingWindow.hasStarted always true)',
        ['metrics'], ['m.offset'],
        _source_edit('sh-metrics-before-the-offset', os.path.join('controller', 'ReportingWindow.kt'),
                     'fun hasStarted(elapsedMs: Long): Boolean = elapsedMs >= startMs', 'fun hasStarted(elapsedMs: Long): Boolean = true'))
    add('sh-keeps-reporting-when-removed', 'Media Session Handler',
        'consumption reporting stays active when the Client Consumption Reporting Configuration has been removed from the Service Access Information (copy of the Media Session Handler, the timer is not stopped on removal)',
        ['reconfigure'], ['x.remove.stopped', 'x.remove.quiet'],
        _source_edit('sh-keeps-reporting-when-removed', os.path.join('controller', 'ConsumptionReportingController.kt'),
                     '        if (updatedClientConsumptionReportingConfiguration == null) {\n            stopReportingTimer(clientId)\n',
                     '        if (updatedClientConsumptionReportingConfiguration == null) {\n'))
    add('af-cannot-keep-session-handler-reports', 'Media AF',
        'the Media AF cannot write the reports that it accepts (dataCollectionDir points to a directory that does not exist, in a copy of maf.yaml)',
        ['consumption', 'metrics'], ['c.stored', 'm.stored'], _af_cannot_keep_reports)
