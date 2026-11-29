<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';

interface Occupation {
  id: string;
  domain: string;
  title_cn: string;
  title_en: string;
  skill_matrix?: Record<string, number>;
  certifications?: string[];
  fault_coverage?: string[];
  works_with?: string[];
  in_crew?: string;
  typical_response_time_minutes?: number;
  data_note?: string;
}

interface CrewType {
  id: string;
  name: string;
  description: string;
  suitable_faults?: string[];
  severity_range?: number[];
  composition?: Record<string, any>;
  skills_required?: string[];
  equipment?: string[];
  response_time_minutes?: number;
  availability_hours?: string;
  authoritative_source?: string;
}

interface EquipCategory {
  category: string;
  description: string;
  components?: Array<{
    code: string;
    name: string;
    failure_modes?: Array<{
      code: string;
      name: string;
      severity_range?: number[];
      [k: string]: any;
    }>;
  }>;
}

const activeTab = ref<'occupations' | 'crews' | 'equipment'>('occupations');
const loading = ref(true);
const errorMsg = ref('');

const occupations = ref<Occupation[]>([]);
const crews = ref<CrewType[]>([]);
const equipmentCategories = ref<EquipCategory[]>([]);

const searchQuery = ref('');
const domainFilter = ref('ALL');
const selectedOccId = ref('OCC_029');

async function loadRoles() {
  loading.value = true;
  errorMsg.value = '';
  try {
    const resp = await fetch('/guide-api/kb/roles');
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    occupations.value = data.occupations || [];
    crews.value = data.crews || [];
    equipmentCategories.value = data.equipment_categories || [];
    if (!occupations.value.some((o) => o.id === selectedOccId.value) && occupations.value.length > 0) {
      selectedOccId.value = occupations.value[0].id;
    }
  } catch (err: any) {
    errorMsg.value = `Backend unreachable (${err?.message || 'offline'}). Start server.py on port 8765 to browse the Role Registry.`;
  } finally {
    loading.value = false;
  }
}

onMounted(loadRoles);

const domainCounts = computed(() => {
  const m = new Map<string, number>();
  occupations.value.forEach((o) => {
    const d = o.domain || 'Other';
    m.set(d, (m.get(d) || 0) + 1);
  });
  return Array.from(m.entries());
});

const filteredOccupations = computed(() => {
  const q = searchQuery.value.trim().toLowerCase();
  return occupations.value.filter((o) => {
    if (domainFilter.value !== 'ALL' && o.domain !== domainFilter.value) return false;
    if (!q) return true;
    return [
      o.id,
      o.title_en,
      o.title_cn,
      o.domain,
      o.in_crew || '',
      ...(o.fault_coverage || []),
      ...(o.certifications || []),
    ]
      .join(' ')
      .toLowerCase()
      .includes(q);
  });
});

const selectedOcc = computed(
  () =>
    occupations.value.find((o) => o.id === selectedOccId.value) ||
    filteredOccupations.value[0] ||
    occupations.value[0] ||
    null
);

const SKILL_AXES = [
  { key: 'mechanical', label: 'MECH' },
  { key: 'electrical', label: 'ELEC' },
  { key: 'instrument', label: 'INST' },
  { key: 'safety', label: 'SAFE' },
  { key: 'inspection', label: 'INSP' },
  { key: 'analysis', label: 'ANAL' },
  { key: 'process', label: 'PROC' },
];

// Compute 7-axis SVG radar polygon for the selected occupation
const radarData = computed(() => {
  const cx = 120;
  const cy = 104;
  const maxR = 72;
  const mat = selectedOcc.value?.skill_matrix || {};
  const pts = SKILL_AXES.map((ax, i) => {
    const angle = (-Math.PI / 2) + (2 * Math.PI * i) / SKILL_AXES.length;
    const val = Math.min(5, Math.max(0, Number(mat[ax.key] || 0)));
    const r = (val / 5) * maxR;
    return {
      label: ax.label,
      val,
      x: cx + r * Math.cos(angle),
      y: cy + r * Math.sin(angle),
      axX: cx + maxR * Math.cos(angle),
      axY: cy + maxR * Math.sin(angle),
      lblX: cx + (maxR + 18) * Math.cos(angle),
      lblY: cy + (maxR + 14) * Math.sin(angle),
    };
  });
  const rings = [1, 2, 3, 4, 5].map((lv) => {
    const r = (lv / 5) * maxR;
    return SKILL_AXES.map((_, i) => {
      const a = (-Math.PI / 2) + (2 * Math.PI * i) / SKILL_AXES.length;
      return `${(cx + r * Math.cos(a)).toFixed(1)},${(cy + r * Math.sin(a)).toFixed(1)}`;
    }).join(' ');
  });
  return {
    cx,
    cy,
    pts,
    rings,
    poly: pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' '),
  };
});

function topSkills(mat?: Record<string, number>) {
  if (!mat) return [];
  return Object.entries(mat)
    .sort((a, b) => Number(b[1]) - Number(a[1]))
    .slice(0, 3)
    .map(([k, v]) => ({ k: k.slice(0, 4).toUpperCase(), v }));
}
</script>

<template>
  <section class="subview-wrap">
    <div class="sv-banner">
      <div class="sv-title-group">
        <span class="sv-eyebrow">CERTIFIED PIPELINE OCCUPATIONS &amp; CREW REGISTRY · NOC 6-16-02</span>
        <h1 class="sv-h1">Role Registry, Canonical Crews &amp; Equipment Failure Taxonomy</h1>
      </div>

      <div class="sv-tabs" role="tablist">
        <button type="button" class="sv-tab" :class="{ active: activeTab === 'occupations' }" @click="activeTab = 'occupations'">
          Occupations ({{ occupations.length }})
        </button>
        <button type="button" class="sv-tab" :class="{ active: activeTab === 'crews' }" @click="activeTab = 'crews'">
          Canonical Crews ({{ crews.length }})
        </button>
        <button type="button" class="sv-tab" :class="{ active: activeTab === 'equipment' }" @click="activeTab = 'equipment'">
          Equipment KB ({{ equipmentCategories.length }})
        </button>
      </div>
    </div>

    <!-- 4-Cell KPI Telemetry Strip -->
    <div class="sv-kpi-strip">
      <div class="sv-kpi accent-terra">
        <div class="sv-kpi-txt">
          <span>Certified Occupations</span>
          <small>Closed ontology (P3 / P4 / F2)</small>
        </div>
        <strong class="sv-kpi-val">{{ occupations.length }}</strong>
      </div>
      <div class="sv-kpi accent-ink">
        <div class="sv-kpi-txt">
          <span>Engineering Domains</span>
          <small>Operations, HSE, Integrity, NDT</small>
        </div>
        <strong class="sv-kpi-val">{{ domainCounts.length }}</strong>
      </div>
      <div class="sv-kpi accent-sage">
        <div class="sv-kpi-txt">
          <span>Canonical Crews</span>
          <small>Exact membership check (P5 / F3)</small>
        </div>
        <strong class="sv-kpi-val">{{ crews.length }}</strong>
      </div>
      <div class="sv-kpi accent-amber">
        <div class="sv-kpi-txt">
          <span>Equipment Systems</span>
          <small>SY/T 6069 &amp; SCADA taxonomy</small>
        </div>
        <strong class="sv-kpi-val">{{ equipmentCategories.length }}</strong>
      </div>
    </div>

    <div v-if="errorMsg" class="sv-card rail-amber">
      <span class="sv-chip amber">BACKEND REQUIRED</span>
      <p style="margin: 8px 0 0; font-size: 13px; color: #57534A;">{{ errorMsg }}</p>
    </div>

    <div v-else-if="loading" class="sv-card sv-empty">Loading certified role and crew registry...</div>

    <!-- =================================================================== -->
    <!-- TAB 1: 50 CERTIFIED OCCUPATIONS (2-Col HMI Cockpit + Radar Profile) -->
    <!-- =================================================================== -->
    <div v-else-if="activeTab === 'occupations'" class="sv-cockpit-wide">
      <div style="display: flex; flex-direction: column; gap: 10px;">
        <div class="sv-card" style="display: flex; flex-direction: column; gap: 8px;">
          <div class="sv-toolbar">
            <input
              v-model="searchQuery"
              type="text"
              class="sv-input"
              placeholder="Search OCC_029, Incident Commander, HSE, certification, or fault class..."
            />
            <span class="sv-chip neutral">{{ filteredOccupations.length }} / {{ occupations.length }} roles</span>
          </div>
          <div class="domain-pills">
            <button type="button" class="dp-btn" :class="{ active: domainFilter === 'ALL' }" @click="domainFilter = 'ALL'">
              All ({{ occupations.length }})
            </button>
            <button
              v-for="[d, cnt] in domainCounts"
              :key="d"
              type="button"
              class="dp-btn"
              :class="{ active: domainFilter === d }"
              @click="domainFilter = d"
            >
              {{ d }} <span>{{ cnt }}</span>
            </button>
          </div>
        </div>

        <div class="sv-grid-3">
          <button
            v-for="o in filteredOccupations"
            :key="o.id"
            type="button"
            class="occ-tile"
            :class="{ selected: selectedOcc?.id === o.id }"
            @click="selectedOccId = o.id"
          >
            <div class="ot-top">
              <span class="sv-chip terracotta mono">{{ o.id }}</span>
              <span v-if="o.in_crew" class="sv-chip sage mono">{{ o.in_crew.replace('CREW_', '') }}</span>
            </div>
            <strong class="ot-en">{{ o.title_en }}</strong>
            <span class="ot-cn">{{ o.title_cn }} · {{ o.domain }}</span>

            <div class="ot-tags">
              <code v-for="f in (o.fault_coverage || []).slice(0, 3)" :key="f">{{ f.replace('FAULT_', '') }}</code>
            </div>

            <div class="ot-skills">
              <span v-for="sk in topSkills(o.skill_matrix)" :key="sk.k">
                {{ sk.k }} <b>{{ sk.v }}</b>
              </span>
            </div>
          </button>
        </div>
      </div>

      <!-- Sticky Occupation Capability & Radar Inspector -->
      <aside class="sv-inspector">
        <section v-if="selectedOcc" class="sv-card rail-terra">
          <div class="sv-card-head">
            <div>
              <span class="sv-eyebrow">OCCUPATION PROFILE INSPECTOR</span>
              <h2 class="sv-h2">{{ selectedOcc.title_en }}</h2>
              <div style="font-size: 12px; color: #6B675E; margin-top: 1px;">
                {{ selectedOcc.title_cn }} · {{ selectedOcc.domain }}
              </div>
            </div>
            <span class="sv-chip terracotta mono">{{ selectedOcc.id }}</span>
          </div>

          <!-- Crisp 7-Axis SVG Capability Radar -->
          <div class="radar-wrap">
            <svg viewBox="0 0 240 206" class="radar-svg" aria-label="7-axis skill matrix">
              <polygon v-for="(ring, idx) in radarData.rings" :key="idx" :points="ring" class="rad-ring" />
              <line
                v-for="pt in radarData.pts"
                :key="pt.label"
                :x1="radarData.cx"
                :y1="radarData.cy"
                :x2="pt.axX"
                :y2="pt.axY"
                class="rad-axis"
              />
              <polygon :points="radarData.poly" class="rad-area" />
              <circle v-for="pt in radarData.pts" :key="`d-${pt.label}`" :cx="pt.x" :cy="pt.y" r="3" class="rad-dot" />
              <text
                v-for="pt in radarData.pts"
                :key="`t-${pt.label}`"
                :x="pt.lblX"
                :y="pt.lblY"
                text-anchor="middle"
                class="rad-lbl"
              >
                {{ pt.label }} ({{ pt.val }})
              </text>
            </svg>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Authorized Fault Coverage (P4 Check)</span>
            <div style="display: flex; flex-wrap: wrap; gap: 4px; margin-top: 2px;">
              <span v-for="f in selectedOcc.fault_coverage || []" :key="f" class="sv-chip sage mono">{{ f }}</span>
            </div>
          </div>

          <div class="sv-kv-box">
            <span class="sv-eyebrow">Crew Tier &amp; Collaborators</span>
            <div style="display: flex; justify-content: space-between; font-size: 12px;">
              <span>Assigned Crew:</span>
              <code class="mono" style="font-weight: 700;">{{ selectedOcc.in_crew || 'Cross-Crew' }}</code>
            </div>
            <div v-if="selectedOcc.works_with?.length" style="display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px;">
              <button
                v-for="peer in selectedOcc.works_with"
                :key="peer"
                type="button"
                class="peer-btn mono"
                @click="selectedOccId = peer"
              >
                {{ peer }} ↗
              </button>
            </div>
          </div>

          <div v-if="selectedOcc.certifications?.length" class="sv-kv-box">
            <span class="sv-eyebrow">Verified Certifications</span>
            <ul class="cert-list">
              <li v-for="cert in selectedOcc.certifications" :key="cert">{{ cert }}</li>
            </ul>
          </div>
        </section>
      </aside>
    </div>

    <!-- TAB 2: 4 Canonical Crew Templates -->
    <div v-else-if="activeTab === 'crews'" class="sv-grid-2">
      <article v-for="c in crews" :key="c.id" class="sv-card rail-sage crew-card">
        <div class="sv-card-head">
          <div>
            <span class="sv-chip sage mono">{{ c.id }}</span>
            <h2 class="sv-h2" style="margin-top: 5px;">{{ c.name }}</h2>
          </div>
          <span v-if="c.severity_range" class="sv-chip amber">
            Severity {{ c.severity_range[0] }}–{{ c.severity_range[1] }}
          </span>
        </div>

        <p style="margin: 0; font-size: 12.5px; color: #4A463E; line-height: 1.5;">{{ c.description }}</p>

        <div class="sv-kv-box">
          <div class="crew-meta-row">
            <span v-if="c.composition?.crew_size"><b>Size:</b> {{ c.composition.crew_size }}</span>
            <span v-if="c.composition?.leader"><b>Leader:</b> {{ c.composition.leader }}</span>
            <span v-if="c.availability_hours"><b>Availability:</b> {{ c.availability_hours }}</span>
          </div>
        </div>

        <div v-if="c.suitable_faults?.length">
          <span class="sv-eyebrow" style="margin-bottom: 4px;">Authorized Fault Classes</span>
          <div style="display: flex; flex-wrap: wrap; gap: 4px;">
            <span v-for="f in c.suitable_faults" :key="f" class="sv-chip neutral mono">{{ f }}</span>
          </div>
        </div>

        <div v-if="c.equipment?.length">
          <span class="sv-eyebrow" style="margin-bottom: 4px;">Core Field Equipment</span>
          <div style="display: flex; flex-wrap: wrap; gap: 4px;">
            <span v-for="eq in c.equipment" :key="eq" class="eq-tag">{{ eq }}</span>
          </div>
        </div>

        <div v-if="c.authoritative_source" class="crew-foot">
          <strong>Standard Reference:</strong> {{ c.authoritative_source }}
        </div>
      </article>
    </div>

    <!-- TAB 3: Equipment Failure Taxonomy -->
    <div v-else class="sv-grid-2">
      <article v-for="cat in equipmentCategories" :key="cat.category" class="sv-card rail-ink crew-card">
        <div class="sv-card-head">
          <div>
            <span class="sv-eyebrow">EQUIPMENT SYSTEM</span>
            <h2 class="sv-h2">{{ cat.category }}</h2>
          </div>
          <span class="sv-chip neutral">{{ cat.components?.length || 0 }} components</span>
        </div>
        <p style="margin: 0; font-size: 12px; color: #545047;">{{ cat.description }}</p>

        <div v-for="comp in cat.components || []" :key="comp.code" class="sv-kv-box">
          <div style="display: flex; align-items: center; gap: 7px; font-size: 12px;">
            <code class="mono" style="font-weight: 700;">{{ comp.code }}</code>
            <strong>{{ comp.name }}</strong>
          </div>
          <div style="display: flex; flex-direction: column; gap: 4px; margin-top: 3px;">
            <div v-for="fm in comp.failure_modes || []" :key="fm.code" style="display: flex; align-items: center; flex-wrap: wrap; gap: 5px; font-size: 11.5px;">
              <span class="sv-chip neutral mono">{{ fm.code }}</span>
              <span>{{ fm.name }}</span>
              <span v-if="fm.severity_range" class="sv-chip amber">Sev {{ fm.severity_range[0] }}–{{ fm.severity_range[1] }}</span>
            </div>
          </div>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
.domain-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.dp-btn {
  border: 1px solid #DFD9CC;
  background: #FAF9F6;
  color: #4D4942;
  font-size: 11px;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: 4px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.dp-btn span {
  font-family: 'JetBrains Mono', Menlo, monospace;
  font-size: 10px;
  color: #7A766E;
}

.dp-btn.active {
  background: #232426;
  border-color: #232426;
  color: #FFFFFF;
}

.dp-btn.active span { color: #D4D0C8; }

.occ-tile {
  background: #FFFFFF;
  border: 1px solid #DDD8CC;
  border-radius: 7px;
  padding: 10px 11px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.14s ease, box-shadow 0.14s ease;
}

.occ-tile:hover { border-color: #B5AFA2; }
.occ-tile.selected {
  border-color: #186A4A;
  box-shadow: inset 3px 0 0 #186A4A, 0 2px 6px rgba(24, 106, 74, 0.08);
  background: #F9FCFA;
}

.ot-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 4px;
}

.ot-en { font-size: 13px; color: #181816; line-height: 1.25; }
.ot-cn { font-size: 11px; color: #6B675E; }

.ot-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 2px;
}

.ot-tags code {
  font-size: 10px;
  background: #F4F3EE;
  border: 1px solid #E3DFD4;
  border-radius: 3px;
  padding: 1px 5px;
  color: #3B3934;
}

.ot-skills {
  display: flex;
  gap: 8px;
  margin-top: auto;
  padding-top: 5px;
  border-top: 1px solid #EFECE4;
  font-family: 'JetBrains Mono', Menlo, monospace;
  font-size: 10px;
  color: #6B675E;
}

.ot-skills b { color: #186A4A; }

.radar-wrap {
  background: #FAF9F6;
  border: 1px solid #EAE6DD;
  border-radius: 6px;
  padding: 6px;
  display: flex;
  justify-content: center;
}

.radar-svg { width: 100%; max-width: 270px; height: auto; }
.rad-ring { fill: none; stroke: #E3DFD4; stroke-width: 1; }
.rad-axis { stroke: #E5E1D7; stroke-width: 1; }
.rad-area { fill: rgba(24, 106, 74, 0.16); stroke: #186A4A; stroke-width: 1.8; }
.rad-dot { fill: #B94E2A; }
.rad-lbl { font-family: 'JetBrains Mono', Menlo, monospace; font-size: 8.5px; font-weight: 700; fill: #46443F; }

.peer-btn {
  border: 1px solid #DFD9CC;
  background: #FFFFFF;
  color: #2B2925;
  font-size: 10.5px;
  font-weight: 600;
  padding: 2px 6px;
  border-radius: 3px;
  cursor: pointer;
}

.peer-btn:hover { border-color: #B94E2A; color: #B94E2A; }

.cert-list {
  margin: 2px 0 0;
  padding-left: 16px;
  font-size: 11.5px;
  color: #3D3B36;
  line-height: 1.48;
}

.crew-card { display: flex; flex-direction: column; gap: 9px; }
.crew-meta-row { display: flex; flex-wrap: wrap; gap: 10px; font-size: 11.5px; color: #3B3934; }
.eq-tag { font-size: 11px; background: #FAF9F6; border: 1px solid #E6E2D8; border-radius: 4px; padding: 2px 7px; color: #3E3B35; }
.crew-foot { border-top: 1px solid #EFECE4; padding-top: 7px; font-size: 11.5px; color: #5E5A52; }
</style>
