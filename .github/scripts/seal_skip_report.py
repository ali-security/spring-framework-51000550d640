"""Print one line per skipped test with the reason found in the test source.

Reads build/seal-skipped/*.tsv (written by the seal init script) and resolves
each skipped test to its skip annotation (@Disabled, @EnabledIf..., ...) or the
assume*() call in its method body, so the build log carries a reason per skip.
"""
import glob
import re

index = {}
for p in glob.glob('**/src/test*/**/*.java', recursive=True) + glob.glob('**/src/test*/**/*.kt', recursive=True):
    parts = p.split('/src/', 1)[1].split('/', 2)
    if len(parts) < 3:
        continue
    fqcn = parts[2].rsplit('.', 1)[0].replace('/', '.')
    index.setdefault(fqcn, p)

ANN = re.compile(r'@(Disabled\w*|Enabled\w*|Ignore|IfProfileValue)\b(\([^)]*\))?')
ASSUME = re.compile(r'\bassum\w*\s*\(.*')


def explain(ann):
    if ann.startswith('@EnabledForTestGroups'):
        return ann + ' -- opt-in test group: only runs when -PtestGroups=<group> is set; upstream CI does not set it'
    if ann.startswith('@Disabled('):
        return ann + ' -- disabled upstream with the given message'
    if ann == '@Disabled':
        return ann + ' -- disabled upstream in source (annotation carries no message)'
    return ann + ' -- upstream conditional-execution annotation'


def class_annotations(lines, simple):
    for i, line in enumerate(lines):
        if re.search(r'\b(class|interface)\s+' + re.escape(simple) + r'\b', line):
            found = []
            for j in range(i, max(-1, i - 10), -1):
                found += [m.group(0) for m in ANN.finditer(lines[j])]
                if j < i and (lines[j].strip().endswith('}') or lines[j].strip().endswith(';')):
                    break
            return found
    return []


def method_reason(lines, method, path):
    for i, line in enumerate(lines):
        if re.search(r'(void|fun)\s+' + re.escape(method) + r'\s*\(', line):
            anns = []
            for j in range(i, max(-1, i - 8), -1):
                anns += [m.group(0) for m in ANN.finditer(lines[j])]
            if anns:
                return '; '.join(explain(a) for a in anns) + ' [method level, %s:%d]' % (path, i + 1)
            depth = 0
            for k in range(i, min(len(lines), i + 60)):
                m = ASSUME.search(lines[k])
                if m:
                    return 'assumption not met at runtime: %s [%s:%d]' % (m.group(0).strip(), path, k + 1)
                depth += lines[k].count('{') - lines[k].count('}')
                if k > i and depth <= 0:
                    break
            return None
    return None


total = unresolved = 0
for tsv in sorted(glob.glob('**/build/seal-skipped/*.tsv', recursive=True)):
    for row in open(tsv):
        row = row.rstrip('\n')
        if not row:
            continue
        total += 1
        cls, name = row.split('\t', 1)
        target = cls if cls.split('$')[0] in index else name
        outer = target.split('$')[0]
        path = index.get(outer)
        reason = None
        if path:
            lines = open(path, encoding='utf-8').read().split('\n')
            if target == cls:
                reason = method_reason(lines, re.sub(r'\(.*', '', name), path)
            if reason is None:
                for simple in reversed(target.split('$')[1:] + [outer.split('.')[-1]]):
                    anns = class_annotations(lines, simple.split('.')[-1])
                    if anns:
                        reason = '; '.join(explain(a) for a in anns) + ' [class level on %s, %s]' % (simple, path)
                        break
        if reason is None:
            unresolved += 1
            reason = 'no skip annotation or assumption found in source'
        print('SKIPPED: %s > %s -- %s' % (cls, name, reason))
print('SKIP REPORT: %d skipped tests listed, %d without a source-level reason' % (total, unresolved))
