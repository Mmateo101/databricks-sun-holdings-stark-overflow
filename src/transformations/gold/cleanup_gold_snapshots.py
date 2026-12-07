# Databricks notebook source
# MAGIC %md
# MAGIC # Drop old Gold snapshots
# MAGIC Every Job run copies Silver into a new `<gold_schema>_<hash>` schema (~14 tables), and the workspace has a table
# MAGIC limit. This last task drops older snapshot schemas, but keeps:
# MAGIC - the current run's snapshot,
# MAGIC - the newest `keep_latest` snapshots (current one included),
# MAGIC - any snapshot used by a review batch (`review_pilot_manifest`), because preparing a batch reads its evidence from it.
# MAGIC
# MAGIC It only touches schemas that match the snapshot name pattern, carry this project's marker comment and are owned by
# MAGIC the configured owner. With `dry_run=true` it only reports what it would drop.

# COMMAND ----------
import json,re,sys
from pathlib import Path
for name,default in (('repo_root',''),('catalog',''),('gold_schema',''),('model_schema',''),('expected_owner',''),
                     ('gold_namespace',''),('keep_latest','2'),('dry_run','false')):
    dbutils.widgets.text(name,default)
root=Path(dbutils.widgets.get('repo_root'))
if not root.is_absolute():raise ValueError('Absolute deployed repo_root required')
sys.path.insert(0,str(root/'src/models'))
from workspace_runtime import MARKER,identifier
catalog=identifier(dbutils.widgets.get('catalog'))
prefix=identifier(dbutils.widgets.get('gold_schema'))
model_schema=identifier(dbutils.widgets.get('model_schema'))
owner=dbutils.widgets.get('expected_owner')
current=identifier(dbutils.widgets.get('gold_namespace'),2)
keep_latest=int(dbutils.widgets.get('keep_latest'))
dry_run=dbutils.widgets.get('dry_run').strip().lower()=='true'
if keep_latest<1:raise ValueError('keep_latest must be at least 1')
if not current.startswith(catalog+'.'):raise ValueError('Current snapshot is outside the configured catalog')
current=current.split('.',1)[1]
if spark.sql('SELECT current_user()').first()[0]!=owner:raise ValueError('Executing identity differs from configured expected_owner')

pattern=re.compile(re.escape(prefix)+r'_[0-9a-f]{12}')
rows=spark.sql(f"SELECT schema_name,schema_owner,comment,created FROM {catalog}.information_schema.schemata").collect()
snapshots=[r for r in rows if pattern.fullmatch(r.schema_name)]
if current not in {r.schema_name for r in snapshots}:raise ValueError('Current snapshot schema not found; nothing dropped')

# COMMAND ----------
def snapshot_of(table_name):
    parts=table_name.split('.')
    return parts[1] if len(parts)==3 and parts[0]==catalog and pattern.fullmatch(parts[1]) else None

def table_exists(name):
    return spark.sql(f"SELECT 1 FROM {catalog}.information_schema.tables WHERE table_schema='{model_schema}' AND table_name='{name}'").count()==1

# Snapshots that a review batch was built from.
in_review=set()
if table_exists('review_pilot_manifest'):
    m=f'{catalog}.{model_schema}'
    refs=spark.sql(f"""SELECT DISTINCT a.source_versions_json
      FROM {m}.review_pilot_manifest r
      JOIN {m}.scenario_model_runs s ON s.model_run_id=r.model_run_id
      JOIN {m}.actor_run_inputs a ON a.model_run_id=s.actor_run_id""").collect()
    for r in refs:
        for ref in json.loads(r.source_versions_json).values():
            name=snapshot_of(ref.get('table',''))
            if name:in_review.add(name)

keep={current}|in_review
latest={current}
owned=[r for r in snapshots if r.schema_owner==owner and r.comment==MARKER]
for r in sorted(owned,key=lambda r:r.created,reverse=True):
    if len(latest)>=keep_latest:break
    latest.add(r.schema_name)
keep|=latest

# COMMAND ----------
dropped,skipped=[],[]
for r in snapshots:
    if r.schema_name in keep:continue
    if r.schema_owner!=owner or r.comment!=MARKER:
        skipped.append(r.schema_name);continue
    if not dry_run:spark.sql(f'DROP SCHEMA {catalog}.{identifier(r.schema_name)} CASCADE')
    dropped.append(r.schema_name)
dbutils.notebook.exit(json.dumps({'status':'dry_run' if dry_run else 'completed','current':current,
    'kept':sorted(keep),'kept_for_review':sorted(in_review),'dropped':dropped,'skipped_not_owned':skipped}))
