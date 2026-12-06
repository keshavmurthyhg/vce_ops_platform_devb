from flask import Blueprint, jsonify

env_data_sync_help_bp = Blueprint('env_data_sync_help', __name__)

_TOPICS = [
    {
        'id': 'overview',
        'title': '🔄 Overview',
        'content': '''
<h3>Data Rehost</h3>
<p>Refreshes a TEST or DEVA deployment's operational data (checklists, history,
preferences, tracker files — anything under a <code>data/</code>,
<code>preferences/</code>, or <code>history/</code> folder anywhere in the app) from
PROD, or between any two configured environments. Everything is diffed first
so you choose exactly what to pull — nothing is copied silently.</p>
<p><strong>Admin only.</strong> Requires the target environment's filesystem
path to be configured first — see "Environment Paths" below.</p>
'''
    },
    {
        'id': 'workflow',
        'title': '✅ Workflow',
        'content': '''
<h3>Workflow</h3>
<ol>
  <li>Pick a source environment (default PROD) and target (TEST or DEVA)</li>
  <li>Review the diff — Added (only on source), Removed (only on target),
      Modified (both, different content)</li>
  <li>Check the files to pull, or use the status filter chips / "select all changed"</li>
  <li>Optionally enable "also remove files missing from source" to mirror deletions</li>
  <li>Confirm — type the target environment's name to proceed</li>
</ol>
<p>Before anything is overwritten or removed, the target's current version of
those files is zipped into <code>env_data_sync/data/backups/</code> automatically.</p>
'''
    },
    {
        'id': 'env-paths',
        'title': '🗂️ Environment Paths',
        'content': '''
<h3>Environment Paths</h3>
<p>This tool copies files directly between filesystem paths — it needs each
environment's deployment root configured first (a local path, or a network/UNC
path reachable from wherever this app is running). Configure these from
Release Manager &gt; Settings &gt; Environment Paths. DEV is always this app's
own running location and can't be changed.</p>
'''
    },
    {
        'id': 'safety',
        'title': '🔒 Safety',
        'content': '''
<h3>Safety</h3>
<ul>
  <li>Every apply re-diffs on the server right before copying — a stale
      selection (e.g. someone else already synced) is rejected rather than
      blindly applied</li>
  <li>Only files under a <code>data/</code>, <code>preferences/</code>, or
      <code>history/</code> folder are ever touched — application code,
      logs, uploads, and secrets are out of scope entirely</li>
  <li>The platform's own admin tools (Data Rehost, Release Manager, Module
      Map) and login/user-account data (<code>data/users.json</code>,
      <code>auth_settings.json</code>, <code>login_audit.jsonl</code>,
      <code>login_lockouts.json</code>, <code>role_defaults.json</code>) are
      never scanned or copied — every environment keeps its own admin
      tooling and its own independent accounts/access</li>
  <li>Deletions are opt-in per apply, never implicit</li>
</ul>
'''
    },
]


@env_data_sync_help_bp.route('/api/help/env_data_sync')
def env_data_sync_help_api():
    return jsonify({
        'module_title': 'Data Rehost — Help',
        'topics': _TOPICS,
    })
