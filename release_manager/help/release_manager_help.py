from flask import Blueprint, jsonify

release_manager_help_bp = Blueprint('release_manager_help', __name__)

_TOPICS = [
    {
        'id': 'overview',
        'title': '🚀 Overview',
        'content': '''
<h3>Release Manager</h3>
<p>Promotes code changes from one environment to another (normally DEVA/DEV &rarr; TEST,
TEST &rarr; PROD), diffing everything first so you choose exactly what ships.
Every promotion goes through Deploy &rarr; Validate &rarr; Finalize, which bumps a
target-local SemVer version, records release notes, and takes an immutable snapshot you can
roll back to at any time. <strong>Admin only.</strong></p>
'''
    },
    {
        'id': 'selective-restore',
        'title': 'Selective File Restore',
        'content': '''
<h3>Restore selected files without a full rollback</h3>
<p>Open <strong>Version History</strong> and choose <strong>Restore files</strong>
on a snapshot-backed release. Filter the snapshot paths, check only the files
or folders you need, and confirm the target environment name.</p>
<p>Release Manager restores only that selection, backs up any existing target
files first, and runs static validation afterward. The environment version and
all unselected files remain unchanged. Restart the target environment after
restoring Python, templates, JavaScript, or CSS.</p>
'''
    },
    {
        'id': 'workflow',
        'title': '✅ Promote & Release Workflow',
        'content': '''
<h3>Workflow</h3>
<ol>
  <li><strong>Diff</strong> — pick source (default DEV, the DEVA workspace) and target (TEST/PROD),
      optionally filter by module, review added/removed/modified files. Click
      <strong>View diff</strong> on any modified file for a full side-by-side
      compare, or use the two download buttons above the table:
      <strong>Download (.xlsx)</strong> for the file-level summary (path,
      status, size, modified date) and <strong>Download Code Changes
      (.xlsx)</strong> for the actual line-by-line content diff of every
      modified file, one worksheet each</li>
  <li><strong>Deploy</strong> — select files to promote and deploy them. This
      locks the target environment (so nobody else can deploy to it at the same
      time), backs up the files about to change (for Cancel), copies the
      selection, and runs static validation (Python syntax check, Jinja tag
      balance check) on what was just deployed</li>
  <li><strong>Validate</strong> — review the automated check results, then
      manually verify the functionality works on the target yourself — the
      automated checks can't exercise a live app, so a manual sign-off
      checkbox is required before you can finalize</li>
  <li><strong>Finalize (Release)</strong> — choose <strong>Feature / Enhancement</strong> and enter
      the next target-local SemVer (for example DEVA <code>1.1.0-alpha.2</code>, TEST
      <code>1.1.0-beta.1</code>, or PROD <code>1.1.0</code>), or choose <strong>Bug fix</strong> for
      the implemented automatic transition (final <code>1.1.0 → 1.1.1</code>; prerelease
      <code>1.1.1-beta.3 → 1.1.1</code>). Add release notes and confirm. Finalize re-runs
      validation/completeness checks, stamps touched modules with the new target version, takes a
      full immutable snapshot, updates the target manifest/history, and releases the lock. See
      <strong>Semantic Versioning</strong> before choosing a version.</li>
  <li><strong>Cancel</strong> — if you deployed but decide not to release,
      Cancel restores the target's pre-deploy files and releases the lock</li>
</ol>
'''
    },
    {
        'id': 'ignore-rules',
        'title': '🙈 Ignoring Environment-Specific Lines',
        'content': '''
<h3>Ignoring Environment-Specific Lines</h3>
<p>Some lines are expected to differ between environments and should never be
treated as a real, promotable change — a debug port number, a per-environment
banner comment, a hand-written path. A handful of these (a file's
<code>port</code>/<code>host</code> binding, <code>common/config.py</code>'s
<code>ENV</code> flag) are already built in. For anything else, mark it
yourself from the compare view:</p>
<ul>
  <li>Open <strong>View diff</strong> on a modified file. Every added, removed
      or modified line has its own checkbox next to it</li>
  <li>Check individual lines, or use the bulk toggles: <strong>Select
      all</strong> at the top, or the per-column <strong>All Added</strong> /
      <strong>All Removed</strong> / <strong>All Modified</strong> checkboxes
      in each side's header — select a whole category at once, then uncheck
      whichever ones turn out to be real changes worth reviewing normally</li>
  <li>Click <strong>Mark selected lines as environment-specific</strong> to
      save them. Any run of digits in a marked line is generalized to match
      any number, so marking one environment's port line automatically
      covers every other environment's numeric variant of that same line too</li>
  <li>Saved lines immediately recolor as grey/italic (env-specific) in that
      file's compare, are excluded from that file's added/removed/modified
      status, and are never overwritten by Deploy — the target's own value is
      always kept for them, even when the rest of the file has a real change</li>
</ul>
<p>These checkboxes only ever create or remove saved rules — they don't
select what gets deployed. Whatever isn't matched by a saved rule (built-in or
custom) is a real difference and gets copied over on Deploy regardless of
anything checked or unchecked in a compare view you aren't actively saving
from.</p>
<p>Manage every saved rule from <strong>Settings &gt; Ignore Patterns</strong> —
review what's been marked, delete a rule you no longer want (its lines go
back to showing as normal differences), or add one manually by path and line
text without needing to find it in a compare first.</p>
'''
    },
    {
        'id': 'semantic-versioning',
        'title': '🔢 Semantic Versioning (DEVA / TEST / PROD)',
        'content': '''
<h3>How versions are maintained</h3>
<p>Each environment owns an independent version manifest:</p>
<ul>
  <li><code>release_manager/data/versions_DEVA.json</code></li>
  <li><code>release_manager/data/versions_TEST.json</code></li>
  <li><code>release_manager/data/versions_PROD.json</code></li>
</ul>
<p>The target environment's manifest—not the source environment's badge—is updated when a release is
finalized. Promoting DEVA code to TEST therefore does not copy the DEVA version string into TEST.
The administrator finalizes a new TEST version after deployment and validation. The same rule applies
when promoting TEST to PROD.</p>

<h3>Version format and ordering</h3>
<p>The current format is Semantic Versioning:</p>
<pre style="background:#f1f5f9;padding:8px 10px;border-radius:6px;font-size:11.5px;overflow-x:auto;">MAJOR.MINOR.PATCH[-STAGE.NUMBER]</pre>
<ul>
  <li><strong>MAJOR</strong> — incompatible or platform-level change.</li>
  <li><strong>MINOR</strong> — backward-compatible feature/enhancement.</li>
  <li><strong>PATCH</strong> — backward-compatible correction.</li>
  <li><strong>STAGE</strong> — optional <code>alpha</code>, <code>beta</code>, or <code>rc</code>.</li>
</ul>
<p>For the same numeric core, precedence is
<code>alpha.N &lt; beta.N &lt; rc.N &lt; final</code>. Within one stage the sequence number increases:
<code>1.2.0-alpha.1 &lt; 1.2.0-alpha.2</code>. A larger numeric core always wins, so
<code>1.2.1-alpha.1</code> is later than <code>1.2.0</code>.</p>

<h3>Environment channel convention</h3>
<ul>
  <li><strong>DEVA</strong> uses alpha candidates, for example <code>1.0.1-alpha.1</code>.</li>
  <li><strong>TEST</strong> uses beta candidates, for example <code>1.0.1-beta.1</code>.</li>
  <li><strong>PROD</strong> uses the final version with no suffix, for example <code>1.0.1</code>.</li>
  <li><strong>RC</strong> is supported when a release-candidate gate is needed before final.</li>
</ul>
<p>This channel mapping is automatic when <strong>Promoted source version</strong> is selected during
Finalize. Release Manager preserves the source numeric core, changes the suffix for the target, and
advances that target's counter. For example, <code>1.0.7-alpha.3</code> becomes
<code>1.0.7-beta.1</code> in TEST and the approved beta becomes <code>1.0.7</code> in PROD.</p>

<h3>Typical promotion example</h3>
<p>On the Promote tab, select the finalized <strong>Source release</strong>. Release Manager resolves
that version to its Git commit and shows only files changed by that commit which still differ on the
target. The "changes after release" comparison is reserved for DEVA Self Promotion.</p>
<p>Environment-specific ignore rules still apply to a release commit. Target-only configuration lines
are masked during comparison and preserved while shared code changes are copied.</p>
<ol>
  <li>Finalize development checkpoints as <code>1.1.0-alpha.1</code>, then
      <code>1.1.0-alpha.2</code> in DEVA.</li>
  <li>Promote the approved code to TEST and finalize it as <code>1.1.0-beta.1</code>. Additional TEST
      corrections become <code>1.1.0-beta.2</code>, or a new numeric patch candidate such as
      <code>1.1.1-beta.1</code> when appropriate.</li>
  <li>Promote the approved TEST candidate to PROD and finalize it as <code>1.1.0</code> (or the matching
      corrected core). The final version has no prerelease suffix.</li>
</ol>
<p>The alpha/beta sequence numbers do not have to match across environments. They count finalized
checkpoints in that environment, not the number of times a file was copied.</p>

<h3>DEVA self promotion</h3>
<p>The Self Promotion tab calculates the version automatically after comparing DEVA with its latest
finalized DEVA release. Choose the version track explicitly:</p>
<ul>
  <li><strong>Continue current alpha</strong> increments only the candidate number, for example
      <code>1.0.6-alpha.1 -&gt; 1.0.6-alpha.2</code>.</li>
  <li><strong>New bug-fix version</strong> increments PATCH and begins a new candidate line, for example
      <code>1.0.6-alpha.1 -&gt; 1.0.7-alpha.1</code>.</li>
  <li><strong>New feature version</strong> increments MINOR, resets PATCH, and begins a new candidate
      line, for example <code>1.0.6-alpha.1 -&gt; 1.1.0-alpha.1</code>.</li>
</ul>
<p>After finalization, Git publishing creates a <code>bug-fix/vVERSION</code> or
<code>feature/vVERSION</code> branch from committed HEAD. It never includes uncommitted files.</p>
<p>Use the Self Promotion steps in order:</p>
<ol>
  <li>Review and select only the changes intended for this release.</li>
  <li>Choose whether to continue the alpha line or start a bug-fix/feature line. Release notes are
      generated automatically from the selected files and grouped by module. You can edit them;
      use <strong>Auto-generate from selection</strong> to replace edits with the current selection.</li>
  <li>Commit selected files. The generated message is <code>bug-fix: vVERSION</code> or
      <code>feature: vVERSION</code>; unselected work is left untouched.</li>
  <li>Complete manual sign-off and finalize the DEVA snapshot and history.</li>
  <li>Push the finalized release branch to Git.</li>
</ol>
<p>Use <strong>Exclude Release Manager</strong> when those process-tool changes do not belong in the
current application promotion. The excluded files remain in DEVA and can be released separately on
the existing numeric line with <strong>Continue current alpha</strong>.</p>

<h3>Feature/Enhancement versus Bug fix</h3>
<p><strong>Feature / Enhancement</strong> requires an explicit version. Use this for normal
alpha/beta/RC checkpoints and for intentional MAJOR/MINOR/PATCH candidates. Except for a target's
first recorded release, the value must be later than its current version.</p>
<p><strong>Bug fix</strong> is automatic:</p>
<ul>
  <li>From a final version, it increments PATCH: <code>1.0.0 → 1.0.1</code>.</li>
  <li>From a prerelease, it keeps the numeric core and produces the final version:
      <code>1.0.1-beta.3 → 1.0.1</code>.</li>
</ul>
<p>Therefore, do not use automatic Bug fix merely to create the next alpha/beta sequence. Choose
Feature / Enhancement and enter the intended prerelease version instead.</p>

<h3>Platform version and module versions</h3>
<p>Every manifest contains both:</p>
<ul>
  <li><strong>platform_version</strong> — the environment badge and latest finalized release.</li>
  <li><strong>modules</strong> — the last release version that changed each module.</li>
</ul>
<p>At Finalize, every module touched by the deployed file set is stamped with the new target version.
Untouched modules keep their previous version. This is why a platform can show
<code>1.0.1-beta.1</code> while an unchanged module still shows <code>1.0.0-beta.8</code>.</p>

<h3>History, rollback, and source of truth</h3>
<p>Finalize records the previous/new versions, changed modules, notes, actor, timestamp, and immutable
snapshot in the target's history. The target-local manifest powers that environment's header badge;
a controller-side copy is retained for the Release Manager Version History tab.</p>
<p>Rollback restores the chosen snapshot and moves <code>platform_version</code> back to that recorded
version. The rollback is appended as a new history event and a pre-rollback snapshot is created, so
history remains auditable even though the active version moves backward. Do not manually edit version
JSON files to change a badge—Finalize and Rollback maintain the manifest, module pointers, snapshots,
and history together.</p>
'''
    },
    {
        'id': 'versions',
        'title': '🏷️ Versions & Rollback',
        'content': '''
<h3>Versions &amp; Rollback</h3>
<p>Choose DEVA, TEST, or PROD in Version History to read that environment's independent
manifest. Each environment tracks its active <code>platform_version</code> plus the last release
version for every changed module. The Version History tab lists every
release and rollback with its previous/new version, timestamp, actor, notes, changed modules, and
snapshot reference. Click
<strong>Restore this version</strong> on any entry to roll the target's code
back to exactly that snapshot (code files only — <code>data/</code>,
<code>logs/</code>, <code>uploads/</code>, <code>outputs/</code> are never
touched by a rollback). Rollback first snapshots the current code, validates the restored files,
moves the target's active version back to the selected release, and appends a rollback event. It does
not create a numerically newer SemVer; the audit trail records that the active code moved backward.</p>
<p>Use the SemVer topic for channel rules and per-module stamping. Do not infer TEST/PROD versions
from the DEVA badge: each environment advances only when its own deployment is finalized.</p>
'''
    },
    {
        'id': 'env-paths',
        'title': '🗂️ Settings — Environment Paths & Ignore Patterns',
        'content': '''
<h3>Environment Paths</h3>
<p>Deploy/Rollback copy files directly between filesystem paths — configure
each environment's deployment root from the Settings tab (a local path, or a
network/UNC path reachable from wherever this app is running). DEV is the DEVA workspace running
this Release Manager and is fixed; TEST and PROD paths are configurable. Saving paths changes where
future compare/deploy/rollback operations read and write—it does not move an existing deployment.</p>
<h3>Ignore Patterns</h3>
<p>The same Settings tab also lists every custom environment-specific-line
rule created from a compare view (see the "Ignoring Environment-Specific
Lines" topic) — review, delete, or manually add one by path and line text.</p>
'''
    },
    {
        'id': 'safety',
        'title': '🔒 Safety',
        'content': '''
<h3>Safety</h3>
<ul>
  <li>Every deploy re-diffs on the server right before copying — a stale
      selection is rejected rather than blindly applied</li>
  <li>Only files inside a registered module folder (or the root
      <code>app.py</code>) are ever touched — <code>data/</code>,
      <code>logs/</code>, <code>uploads/</code>, <code>outputs/</code> are
      out of scope entirely, including during rollback</li>
  <li>Data Rehost, Release Manager, and Module Map are never themselves
      promotable — every environment already runs the same copy of these
      admin/meta tools, so they are not something DEV ships independently to TEST/PROD. Admin console
      routes, templates, JavaScript, and help under <code>common/</code> <strong>are promotable
      application code</strong> and remain together in scope; target-local users, credentials, and
      preferences remain safe because their data directories are excluded</li>
  <li>An advisory lock prevents two admins from deploying to the same target
      at once (auto-expires after 30 minutes if abandoned)</li>
  <li>Static validation (syntax/template checks) plus a mandatory manual
      sign-off gate every Finalize — this tool cannot claim automated
      functional testing of a separate running deployment</li>
  <li>Finalize re-validates deployed files and re-diffs source versus target. If files changed after
      Deploy, removals are incomplete, or unexpected differences remain, the release is rejected and
      must be cancelled/corrected rather than frozen under a misleading version</li>
  <li>Lines that are expected to differ per environment — a built-in one
      like an <code>app.py</code>'s <code>port</code>/<code>host</code>
      binding or <code>common/config.py</code>'s <code>ENV</code> flag, or a
      custom one an admin marked from a compare view (see "Ignoring
      Environment-Specific Lines") — never show up as a difference on their
      own, and are never overwritten even when the rest of that same file
      has a real, promoted change</li>
  <li>Data Rehost and Release Manager are admin-only end to end: every route
      hard-checks admin access on top of the ACL system, and neither module
      can be granted to a non-admin account from the admin console at all</li>
</ul>
'''
    },
]


@release_manager_help_bp.route('/api/help/release_manager')
def release_manager_help_api():
    return jsonify({
        'module_title': 'Release Manager — Help',
        'topics': _TOPICS,
    })
