"""Compare restored pilot data to a quiescent source and verify Git objects."""
import argparse
import json
import re
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--docker', default='docker')
parser.add_argument('--source', default='mango-code')
parser.add_argument('--restored', required=True)
parser.add_argument('--repo', required=True, help='owner/repository of the pilot fixture')
args = parser.parse_args()
if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.repo):
    raise SystemExit('Invalid repository')


def cmd(arguments):
    return subprocess.check_output([args.docker, *arguments], text=True).strip()


def sql(project, database, query):
    return cmd(['exec', project + '-db-1', 'psql', '-U', 'postgres', '-d', database, '-Atc', query])


report = {}
for database, table in [('gitea', 'user'), ('gitea', 'repository'), ('gitea', 'issue'), ('mango', 'tasks'), ('mango', 'audit')]:
    query = 'SELECT count(*) FROM "' + table + '"'
    source, restored = [sql(project, database, query) for project in (args.source, args.restored)]
    if source != restored:
        raise SystemExit(f'Count mismatch: {database}.{table}')
    report[database + '.' + table] = int(restored)
for table in ('tasks', 'budgets'):
    query = "SELECT md5(coalesce(string_agg(t::text, chr(10) ORDER BY t::text),'')) FROM " + table + ' t'
    if sql(args.source, 'mango', query) != sql(args.restored, 'mango', query):
        raise SystemExit(f'Content mismatch: {table}')
refs = []
for project in (args.source, args.restored):
    git = ['exec', '--user', 'git', project + '-gitea-1', 'git', '--git-dir=/data/git/repositories/' + args.repo + '.git']
    refs.append(cmd(git + ['show-ref']))
    cmd(git + ['fsck', '--full'])
if refs[0] != refs[1]:
    raise SystemExit('Git refs differ')
report.update(tasks_and_budgets_content='identical', git_refs=refs[1].splitlines(), git_fsck='passed both')
print(json.dumps(report, indent=2))
