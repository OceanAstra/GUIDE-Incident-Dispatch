<script setup lang="ts">
import { computed, ref } from 'vue';

export interface SessionAuditEntry {
  id: string;
  timestamp: string;
  action: 'SIGNED_OFF' | 'REVIEW_RECORDED' | 'ESCALATED' | 'TELEMETRY_TOGGLED' | 'ENGINE_SWITCHED' | 'CASE_LOADED';
  caseUid: string;
  engine: string;
  route: string;
  note: string;
}

const props = defineProps<{
  caseDir: string;
  caseUid: string;
  engine: string;
  injectTelemetry: boolean;
  apiData: Record<string, any> | null;
  sessionEvents: SessionAuditEntry[];
}>();

const copied = ref(false);
const downloading = ref(false);
const jsonTab = ref<'full' | 'patches' | 'verdicts' | 'provenance'>('full');

const auditObj = computed(() => {
  if (!props.apiData) return {};
  const d = props.apiData;
  return {
    schema: 'GUIDE-AUDIT-TRACE-1',
    case_uid: d.case_uid,
    engine: d.engine || props.engine,
    inject_telemetry: Boolean(d.inject_telemetry),
    telemetry_mode: d.telemetry_mode || (d.inject_telemetry ? 'synthetic_counterfactual' : 'recorded_incident'),
    provenance_audit_note: d.provenance_audit_note || '',
    latency_ms: d.latency_ms,
    provenance: d.provenance_rows,
    raw_candidate: d.raw_candidate,
    guarded_candidate: d.guarded_candidate,
    guard_patches: d.patches,
    pre_verification: d.pre_verification,
    post_verification: d.post_verification,
    route_result: d.route_result,
  };
});

const displayedJson = computed(() => {
  const obj: any = auditObj.value;
  if (jsonTab.value === 'patches') return JSON.stringify(obj.guard_patches || [], null, 2);
  if (jsonTab.value === 'verdicts') {
    return JSON.stringify(
      { pre: obj.pre_verification, post: obj.post_verification, route: obj.route_result },
      null,
      2
    );
  }
  if (jsonTab.value === 'provenance') return JSON.stringify(obj.provenance || [], null, 2);
  return JSON.stringify(obj, null, 2);
});

async function copyJson() {
  try {
    await navigator.clipboard.writeText(displayedJson.value);
    copied.value = true;
    setTimeout(() => (copied.value = false), 1800);
  } catch {
    copied.value = false;
  }
}

async function downloadBundle() {
  downloading.value = true;
  try {
    let text = JSON.stringify(auditObj.value, null, 2);
    try {
      const resp = await fetch(
        `/guide-api/audit/${encodeURIComponent(props.caseDir)}?inject_telemetry=${props.injectTelemetry}&engine=${props.engine}`
      );
      if (resp.ok) {
        text = JSON.stringify(await resp.json(), null, 2);
      }
    } catch {
      // Fallback to local snapshot
    }
    const blob = new Blob([text], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${props.caseDir}_${props.engine}_audit.json`;
    a.click();
    URL.revokeObjectURL(url);
  } finally {
    downloading.value = false;
  }
}

function actionTone(action: SessionAuditEntry['action']): string {
  if (action === 'SIGNED_OFF') return 'sage';
  if (action === 'ESCALATED') return 'crimson';
  if (action === 'TELEMETRY_TOGGLED') return 'amber';
  return 'neutral';
}

const patchCount = computed(() => props.apiData?.patches?.length || 0);
const routeVal = computed(() => props.apiData?.route_result?.route || 'REVIEW');
const latVal = computed(() => `${Number(props.apiData?.latency_ms || 0).toFixed(2)} ms`);
</script>

<template>
  <section class="subview-wrap">
    <div class="sv-banner">
      <div class="sv-title-group">
        <span class="sv-eyebrow">IMMUTABLE TRACEABILITY &amp; OPERATOR AUDIT LEDGER</span>
        <h1 class="sv-h1">Audit Log — <code class="mono">{{ caseUid }}</code></h1>
      </div>

      <div style="display: flex; gap: 8px; flex-wrap: wrap;">
        <button type="button" class="sv-btn" @click="copyJson">
          {{ copied ? '✓ Copied JSON' : 'Copy View JSON' }}
        </button>
        <button type="button" class="sv-btn accent" :disabled="downloading" @click="downloadBundle">
          {{ downloading ? 'Exporting...' : 'Download Audit Bundle (.json)' }}
        </button>
      </div>
    </div>

    <!-- 4-Cell Audit Integrity Strip -->
    <div class="sv-kpi-strip">
      <div class="sv-kpi accent-ink">
        <div class="sv-kpi-txt">
          <span>Active Engine</span>
          <small>Version-separated tree</small>
        </div>
        <strong class="sv-kpi-val" style="font-size: 15px;">{{ engine === 'r26_v2' ? 'R26 v2' : 'frozen vNext' }}</strong>
      </div>
      <div class="sv-kpi accent-terra">
        <div class="sv-kpi-txt">
          <span>Logged GuardPatches</span>
          <small>0 unattributed edits</small>
        </div>
        <strong class="sv-kpi-val">{{ patchCount }}</strong>
      </div>
      <div class="sv-kpi accent-sage">
        <div class="sv-kpi-txt">
          <span>Deterministic Time</span>
          <small>Local guard + verifier</small>
        </div>
        <strong class="sv-kpi-val" style="font-size: 16px;">{{ latVal }}</strong>
      </div>
      <div class="sv-kpi accent-amber">
        <div class="sv-kpi-txt">
          <span>Conservative Route</span>
          <small>{{ sessionEvents.length }} session event(s)</small>
        </div>
        <strong class="sv-kpi-val" style="font-size: 15px;">{{ routeVal }}</strong>
      </div>
    </div>

    <div class="sv-cockpit-half">
      <div style="display: flex; flex-direction: column; gap: 12px;">
        <section class="sv-card rail-ink">
          <div class="sv-card-head">
            <div>
              <span class="sv-eyebrow">LIVE OPERATOR SESSION LOG</span>
              <h2 class="sv-h2">Human-in-the-Loop Decisions &amp; Counterfactual Probes</h2>
            </div>
            <span class="sv-chip neutral">{{ sessionEvents.length }} events</span>
          </div>

          <div v-if="sessionEvents.length === 0" class="sv-empty">
            No operator actions recorded yet in this session.
          </div>

          <table v-else class="sv-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Event</th>
                <th>Case &amp; Engine</th>
                <th>Route</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="ev in sessionEvents" :key="ev.id">
                <td class="mono" style="font-size: 11px; white-space: nowrap;">{{ ev.timestamp }}</td>
                <td><span class="sv-chip mono" :class="actionTone(ev.action)">{{ ev.action }}</span></td>
                <td>
                  <div class="mono" style="font-size: 11px;">{{ ev.caseUid }}</div>
                  <div style="font-size: 10.5px; color: #6B675E;">{{ ev.engine }}</div>
                </td>
                <td><span class="sv-chip amber mono">{{ ev.route }}</span></td>
                <td style="font-size: 11.5px;">{{ ev.note }}</td>
              </tr>
            </tbody>
          </table>
        </section>

        <section class="sv-card rail-terra">
          <div class="sv-card-head">
            <div>
              <span class="sv-eyebrow">GUARDPATCH FIELD-LEVEL DIFFS</span>
              <h2 class="sv-h2">Deterministic Edits on Current Case</h2>
            </div>
            <span class="sv-chip terracotta">{{ patchCount }} patches</span>
          </div>

          <div v-if="!patchCount" class="sv-empty">
            Zero deterministic mutations needed on this candidate (non-interference preserved).
          </div>

          <div v-else class="diff-cards">
            <div v-for="p in apiData?.patches || []" :key="p.index" class="patch-item">
              <div class="pi-head">
                <div style="display: flex; align-items: center; gap: 6px;">
                  <span class="sv-chip terracotta mono">#{{ p.index }}</span>
                  <code class="mono" style="font-weight: 700; font-size: 11.5px;">{{ p.rule_id }}</code>
                  <span class="sv-chip neutral mono">{{ p.field }}</span>
                </div>
                <span class="pi-basis">{{ p.citation || p.reason }}</span>
              </div>
              <div class="pi-diff mono">
                <div class="diff-old">- {{ JSON.stringify(p.old_value) }}</div>
                <div class="diff-new">+ {{ JSON.stringify(p.new_value) }}</div>
              </div>
            </div>
          </div>
        </section>
      </div>

      <!-- Right: Structured Trace Inspector -->
      <section class="sv-card rail-sage sv-inspector">
        <div class="sv-card-head">
          <div>
            <span class="sv-eyebrow">MACHINE-READABLE TRACE</span>
            <h2 class="sv-h2">GUIDE-AUDIT-TRACE-1 Payload</h2>
          </div>
          <div class="sv-tabs">
            <button type="button" class="sv-tab" :class="{ active: jsonTab === 'full' }" @click="jsonTab = 'full'">Full</button>
            <button type="button" class="sv-tab" :class="{ active: jsonTab === 'patches' }" @click="jsonTab = 'patches'">Patches</button>
            <button type="button" class="sv-tab" :class="{ active: jsonTab === 'verdicts' }" @click="jsonTab = 'verdicts'">Verdicts</button>
            <button type="button" class="sv-tab" :class="{ active: jsonTab === 'provenance' }" @click="jsonTab = 'provenance'">Prov.</button>
          </div>
        </div>
        <pre class="json-pre">{{ displayedJson }}</pre>
      </section>
    </div>
  </section>
</template>

<style scoped>
.diff-cards {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.patch-item {
  border: 1px solid #EAE6DD;
  border-radius: 5px;
  background: #FAF9F6;
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.pi-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.pi-basis {
  font-size: 10.5px;
  color: #5C5850;
  background: #FFFFFF;
  border: 1px solid #E2DDD2;
  border-radius: 3px;
  padding: 1px 6px;
}

.pi-diff {
  font-size: 11px;
  line-height: 1.45;
  padding: 5px 7px;
  background: #FFFFFF;
  border: 1px solid #ECEAE4;
  border-radius: 4px;
}

.diff-old { color: #8A2C22; }
.diff-new { color: #186A4A; font-weight: 600; }

.json-pre {
  margin: 0;
  padding: 11px 12px;
  background: #FAF9F6;
  border: 1px solid #E5E0D5;
  border-radius: 5px;
  font-size: 11px;
  line-height: 1.48;
  color: #252320;
  max-height: 620px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
}
</style>
