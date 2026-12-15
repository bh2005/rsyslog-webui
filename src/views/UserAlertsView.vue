<template>
  <div>
    <div class="page-header">
      <div class="page-header-title">
        <h1>Alerts-Verwaltung</h1>
        <p>Persönliche Alerts, E-Mail-Versand und Ausnahmen</p>
      </div>
      <button v-if="tab === 'alerts'" class="btn btn-primary btn-sm" @click="openCreate">+ Neuer Alert</button>
    </div>

    <div v-if="message" :class="['alert', msgType === 'error' ? 'alert-error' : 'alert-success']">{{ message }}</div>

    <div class="tab-bar">
      <button :class="['tab-btn', { active: tab === 'alerts' }]" @click="tab = 'alerts'">Persönliche Alerts ({{ alerts.length }})</button>
      <button :class="['tab-btn', { active: tab === 'versand' }]" @click="tab = 'versand'">E-Mail-Versand</button>
      <button :class="['tab-btn', { active: tab === 'ausnahmen' }]" @click="tab = 'ausnahmen'">Ausnahmen ({{ email.exclusions.length }})</button>
    </div>

    <div v-if="tab === 'alerts'" class="card">
      <div class="card-header">Alerts ({{ alerts.length }})</div>

      <table class="data-table" v-if="alerts.length">
        <thead>
          <tr>
            <th>Benutzer</th>
            <th>Bedingung</th>
            <th>Hosts</th>
            <th style="width:100px;">Aktionen</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="a in alerts" :key="a.username + a.id">
            <td style="font-weight:500;">
              {{ a.username }}
              <div class="text-muted text-sm">{{ emailFor(a.username) || '— keine E-Mail hinterlegt —' }}</div>
            </td>
            <td class="text-sm">{{ alertDescription(a) }}</td>
            <td>
              <div class="tag-row">
                <span v-if="!a.hosts.length" class="text-muted" style="font-size:12px;">alle Hosts des Users</span>
                <span v-for="h in a.hosts" :key="h" class="badge badge-gray" style="font-size:10px;font-family:monospace;">{{ h }}</span>
              </div>
            </td>
            <td>
              <button class="btn btn-danger btn-sm" @click="deleteAlert(a)">Löschen</button>
            </td>
          </tr>
        </tbody>
      </table>
      <div v-else class="card-body text-muted" style="padding:32px;text-align:center;font-size:13px;">
        Noch keine persönlichen Alerts eingerichtet.
      </div>
    </div>

    <div v-if="tab === 'versand'" class="card">
      <div class="card-header">
        <span>E-Mail-Versand (Sammelmail je Host)</span>
        <label class="toggle-label">
          <input type="checkbox" v-model="email.enabled" />
          <span class="toggle-track"><span class="toggle-thumb" /></span>
          <span class="toggle-text">{{ email.enabled ? 'Aktiv' : 'Deaktiviert' }}</span>
        </label>
      </div>
      <div class="card-body">
        <div class="alert alert-info mb-3">
          <svg style="width:16px;height:16px;stroke:currentColor;fill:none;stroke-width:2;flex-shrink:0;" viewBox="0 0 24 24">
            <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/>
            <line x1="12" y1="16" x2="12.01" y2="16"/>
          </svg>
          Empfänger und Host-Filter werden aus der
          <router-link to="/users" style="color:var(--ks-700);font-weight:600;">Benutzerverwaltung</router-link>
          abgeleitet.
        </div>

        <div :class="{ 'settings-disabled': !email.enabled }">
          <div class="settings-grid mb-3">
            <div class="form-group" style="flex:2">
              <label>SMTP-Server</label>
              <input class="input" v-model="email.smtp_server" placeholder="mail-gw.dmz.example.net"
                     :disabled="!email.enabled" />
            </div>
            <div class="form-group">
              <label>SMTP-Port</label>
              <input class="input" type="number" v-model.number="email.smtp_port"
                     :disabled="!email.enabled" />
            </div>
          </div>
          <div class="settings-grid mb-3">
            <div class="form-group">
              <label>Absender (From)</label>
              <input class="input" type="email" v-model="email.mail_from" placeholder="syslog@example.net"
                     :disabled="!email.enabled" />
            </div>
            <div class="form-group">
              <label>Min. Schweregrad</label>
              <select class="input" v-model.number="email.min_severity"
                      :disabled="!email.enabled">
                <option :value="0">0 — emerg</option>
                <option :value="1">1 — alert</option>
                <option :value="2">2 — crit</option>
                <option :value="3">3 — err</option>
                <option :value="4">4 — warning</option>
                <option :value="5">5 — notice</option>
                <option :value="6">6 — info</option>
              </select>
            </div>
            <div class="form-group">
              <label>Sammelmail spätestens nach (Min.)</label>
              <input class="input" type="number" v-model.number="email.bulk_interval_min" min="1" max="1440"
                     :disabled="!email.enabled" />
            </div>
            <div class="form-group">
              <label>… oder ab Meldungen je Host</label>
              <input class="input" type="number" v-model.number="email.bulk_max_messages" min="1" max="1000"
                     :disabled="!email.enabled" />
            </div>
          </div>

          <div v-if="email.enabled && alertUsers.length > 0" class="mb-3">
            <div class="section-label mb-2">Aktive Alert-Regeln</div>
            <div class="alert-rules">
              <div v-for="u in alertUsers" :key="u.username" class="alert-rule-row">
                <span class="badge badge-blue font-mono">{{ u.username }}</span>
                <svg style="width:14px;height:14px;stroke:var(--text-muted);fill:none;stroke-width:2;flex-shrink:0;" viewBox="0 0 24 24">
                  <path d="M5 12h14M12 5l7 7-7 7"/>
                </svg>
                <span class="text-muted" style="font-size:12px;">{{ u.email }}</span>
                <span class="text-muted" style="font-size:11px;margin-left:4px;">
                  {{ u.hosts.length ? `(${u.hosts.join(', ')})` : '(alle Hosts)' }}
                </span>
              </div>
            </div>
          </div>
          <div v-else-if="email.enabled" class="text-muted text-sm mb-3">
            Keine Benutzer mit E-Mail-Adresse.
            <router-link to="/users" style="color:var(--ks-500);">Jetzt konfigurieren →</router-link>
          </div>
        </div>

        <div class="action-row">
          <button class="btn btn-primary btn-sm" @click="saveEmail" :disabled="savingEmail">
            {{ savingEmail ? 'Speichert …' : 'Speichern' }}
          </button>
          <button class="btn btn-ghost btn-sm" @click="regenerateEmail">
            Neu generieren
          </button>
        </div>
      </div>
    </div>

    <div v-if="tab === 'ausnahmen'" class="card">
      <div class="card-header"><span>Ausnahmen (nie per E-Mail melden)</span></div>
      <div class="card-body">
        <div>
          <div class="mb-3">
            <div class="text-muted text-sm mb-2">
              Eine Meldung wird nicht gemailt, wenn sie auf <b>alle</b> ausgefüllten Felder einer Zeile passt
              (Programm und Host exakt, Text als Teilstring). Gilt für die Sammelmails und die persönlichen Alarme.
            </div>
            <div v-for="(x, i) in email.exclusions" :key="i" class="alert-rule-row" style="gap:6px;flex-wrap:wrap;">
              <input class="input" style="width:110px" v-model="x.program" placeholder="Programm (aide)"
                     :disabled="!email.enabled" />
              <input class="input" style="width:150px" v-model="x.host" placeholder="Host (optional)"
                     :disabled="!email.enabled" />
              <input class="input" style="flex:1;min-width:200px" v-model="x.contains" placeholder="Text enthält …"
                     :disabled="!email.enabled" />
              <input class="input" style="width:170px" v-model="x.comment" placeholder="Kommentar"
                     :disabled="!email.enabled" />
              <button class="btn btn-ghost btn-sm" @click="email.exclusions.splice(i, 1)"
                      :disabled="!email.enabled" title="Entfernen">✕</button>
            </div>
            <button class="btn btn-ghost btn-sm mt-2" @click="email.exclusions.push({ program: '', host: '', contains: '', comment: '' })"
                    :disabled="!email.enabled">+ Ausnahme hinzufügen</button>
          </div>

        </div>

        <div class="action-row">
          <button class="btn btn-primary btn-sm" @click="saveEmail" :disabled="savingEmail">
            {{ savingEmail ? 'Speichert …' : 'Speichern' }}
          </button>
          <button class="btn btn-ghost btn-sm" @click="regenerateEmail">
            Neu generieren
          </button>
        </div>
      </div>
    </div>

    <!-- Create Modal -->
    <div v-if="showModal" class="modal-overlay" @click.self="closeModal">
      <div class="modal">
        <div class="modal-header">
          <h3>Neuer Alert</h3>
          <button class="modal-close" @click="closeModal">✕</button>
        </div>
        <div class="modal-body">
          <div class="form-row">
            <label class="form-label">Benutzer</label>
            <select v-model="form.username" class="select-inline">
              <option value="" disabled>— auswählen —</option>
              <option v-for="u in users" :key="u.username" :value="u.username">
                {{ u.username }}{{ u.email ? ` (${u.email})` : ' — keine E-Mail!' }}
              </option>
            </select>
          </div>
          <div class="form-row">
            <label class="form-label">Freitext (im Log-Inhalt, optional)</label>
            <input v-model="form.pattern" class="form-input" placeholder="z.B. Connection refused" />
          </div>
          <div class="form-row">
            <label class="form-label">Mindest-Schweregrad (optional)</label>
            <select v-model.number="form.min_severity" class="select-inline">
              <option :value="null">Kein Schweregrad-Filter</option>
              <option v-for="(label, sev) in severityOptions" :key="sev" :value="Number(sev)">{{ label }}</option>
            </select>
          </div>
          <div class="form-row">
            <label class="form-label">Facility (optional)</label>
            <select v-model="form.facility" class="select-inline">
              <option value="">Keine Facility-Filter</option>
              <option v-for="f in facilityOptions" :key="f" :value="f">{{ f }}</option>
            </select>
          </div>
          <div class="form-row">
            <label class="form-label">Programm (optional)</label>
            <input v-model="form.program" class="form-input" placeholder="z.B. sshd, kernel …" />
          </div>
          <div class="form-row">
            <label class="form-label">Hosts <span class="text-muted">(leer = alle Hosts des Users)</span></label>
            <div class="checkbox-grid">
              <label v-if="!availableHosts.length" class="text-muted" style="font-size:12px;">Keine Hosts definiert.</label>
              <label v-for="h in availableHosts" :key="h.name" class="checkbox-item">
                <input type="checkbox" :value="h.name" v-model="form.hosts" />
                <span class="checkbox-label">{{ h.name }}</span>
              </label>
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <button class="btn btn-ghost" @click="closeModal">Abbrechen</button>
          <button class="btn btn-primary" @click="save" :disabled="saving || !form.username">
            {{ saving ? 'Wird gespeichert…' : 'Erstellen' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue';
import { useRoute } from 'vue-router';
import { apiClient } from '../api';

interface AdminAlert {
  id: string; username: string; pattern: string; min_severity: number | null;
  facility: string; program: string; hosts: string[];
}
interface UserRef { username: string; email: string; }
interface HostRef { name: string; display_name: string; ip: string; }

interface AlertUser { username: string; email: string; hosts: string[]; }
const canEdit = true;   // Seite ist nur fuer Admins erreichbar (Router)
const route = useRoute();
const tab = ref<'alerts' | 'versand' | 'ausnahmen'>('alerts');
if (typeof route.query.tab === 'string' && ['alerts', 'versand', 'ausnahmen'].includes(route.query.tab)) {
  tab.value = route.query.tab as typeof tab.value;
}
const email = reactive({
  enabled: false, smtp_server: '', smtp_port: 25,
  mail_from: '', min_severity: 4, bulk_interval_min: 30, bulk_max_messages: 50,
  exclusions: [] as { program: string; host: string; contains: string; comment: string }[],
});
const alertUsers  = ref<AlertUser[]>([]);
const savingEmail = ref(false);

async function saveEmail() {
  savingEmail.value = true;
  try {
    await apiClient.put('/settings/email', { ...email });
    flash('E-Mail-Einstellungen gespeichert.');
  } catch (e: any) { flash(e.response?.data?.detail ?? 'Fehler.', 'error'); }
  finally { savingEmail.value = false; }
}

async function regenerateEmail() {
  // Erst speichern, sonst wird die Konfiguration aus dem alten Stand erzeugt
  savingEmail.value = true;
  try {
    await apiClient.put('/settings/email', { ...email });
    await apiClient.post('/settings/email/regenerate');
    flash('E-Mail-Einstellungen gespeichert und Konfiguration neu generiert.');
  } catch (e: any) { flash(e.response?.data?.detail ?? 'Fehler.', 'error'); }
  finally { savingEmail.value = false; }
}

const alerts         = ref<AdminAlert[]>([]);
const users          = ref<UserRef[]>([]);
const availableHosts = ref<HostRef[]>([]);
const message  = ref('');
const msgType  = ref<'success' | 'error'>('success');
const saving   = ref(false);
const showModal = ref(false);

const form = reactive<{
  username: string; pattern: string; min_severity: number | null;
  facility: string; program: string; hosts: string[];
}>({ username: '', pattern: '', min_severity: null, facility: '', program: '', hosts: [] });

const severityOptions: Record<number, string> = {
  0: 'Emergency', 1: 'Alert', 2: 'Critical', 3: 'Error',
  4: 'Warning', 5: 'Notice', 6: 'Info', 7: 'Debug',
};
const facilityOptions = [
  'kern', 'user', 'mail', 'daemon', 'auth', 'syslog', 'lpr', 'news', 'cron',
  'local0', 'local1', 'local2', 'local3', 'local4', 'local5', 'local6', 'local7',
];

function alertDescription(a: AdminAlert): string {
  const parts: string[] = [];
  if (a.pattern) parts.push(`Text "${a.pattern}"`);
  if (a.min_severity !== null) parts.push(`ab ${severityOptions[a.min_severity] ?? a.min_severity}`);
  if (a.facility) parts.push(`Facility ${a.facility}`);
  if (a.program) parts.push(`Programm "${a.program}"`);
  return parts.join(' + ');
}

function emailFor(username: string): string {
  return users.value.find(u => u.username === username)?.email ?? '';
}

function flash(msg: string, type: 'success' | 'error' = 'success') {
  message.value = msg; msgType.value = type;
  setTimeout(() => { message.value = ''; }, 4000);
}

async function load() {
  const [a, u, h, e] = await Promise.all([
    apiClient.get('/user-alerts'),
    apiClient.get('/users'),
    apiClient.get('/settings/hosts'),
    apiClient.get('/settings/email'),
  ]);
  Object.assign(email, { exclusions: [], ...e.data });
  alertUsers.value     = (u.data as AlertUser[]).filter(x => x.email);
  alerts.value         = a.data;
  users.value          = u.data;
  availableHosts.value = h.data;
}

function openCreate() {
  Object.assign(form, { username: '', pattern: '', min_severity: null, facility: '', program: '', hosts: [] });
  showModal.value = true;
}

function closeModal() { showModal.value = false; }

async function save() {
  if (!form.username) return;
  saving.value = true;
  try {
    const { username, ...data } = form;
    await apiClient.post(`/user-alerts/${username}`, data);
    flash(`Alert für "${username}" erstellt.`);
    closeModal();
    await load();
  } catch (e: any) {
    flash(e.response?.data?.detail ?? 'Fehler beim Speichern.', 'error');
  } finally {
    saving.value = false;
  }
}

async function deleteAlert(a: AdminAlert) {
  if (!confirm(`Alert von "${a.username}" wirklich löschen?`)) return;
  try {
    await apiClient.delete(`/user-alerts/${a.username}/${a.id}`);
    flash('Alert gelöscht.');
    await load();
  } catch (e: any) {
    flash(e.response?.data?.detail ?? 'Fehler beim Löschen.', 'error');
  }
}

onMounted(load);
</script>

<style scoped>
.tag-row { display: flex; flex-wrap: wrap; gap: 4px; }
.text-muted { color: var(--text-muted); }
.text-sm { font-size: 12px; }

/* Modal (gleiches Muster wie GroupsView.vue) */
.modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,.45);
  display: flex; align-items: center; justify-content: center; z-index: 100; }
.modal { background: var(--card-bg); border-radius: 10px; width: 480px; max-width: 95vw;
  max-height: 90vh; overflow-y: auto; box-shadow: 0 20px 60px rgba(0,0,0,.25); }
.modal-header { display: flex; justify-content: space-between; align-items: center;
  padding: 18px 20px; border-bottom: 1px solid var(--border); }
.modal-header h3 { margin: 0; font-size: 16px; }
.modal-close { background: none; border: none; cursor: pointer; font-size: 18px; opacity: .5; }
.modal-close:hover { opacity: 1; }
.modal-body { padding: 20px; display: flex; flex-direction: column; gap: 16px; }
.modal-footer { display: flex; justify-content: flex-end; gap: 8px;
  padding: 14px 20px; border-top: 1px solid var(--border); }

.form-row { display: flex; flex-direction: column; gap: 5px; }
.form-label { font-size: 13px; font-weight: 500; }

.checkbox-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 6px; max-height: 160px; overflow-y: auto;
  border: 1px solid var(--border); border-radius: 6px; padding: 8px; }
.checkbox-item { display: flex; align-items: center; gap: 6px; cursor: pointer; padding: 3px 4px;
  border-radius: 4px; font-size: 13px; }
.checkbox-item:hover { background: var(--ks-50); }

/* ── Tabs / Versand (aus den Einstellungen hierher umgezogen) ───────────── */
.tab-bar { display: flex; gap: 2px; border-bottom: 2px solid var(--border); margin-bottom: 20px;
  overflow-x: auto; overflow-y: hidden; padding-top: 4px; }
.tab-btn { display: flex; align-items: center; gap: 6px; padding: 12px 18px; background: none; border: none;
  border-bottom: 2px solid transparent; margin-bottom: -2px; font-size: 13px; font-weight: 500;
  color: var(--text-muted); cursor: pointer; white-space: nowrap; transition: color .15s, border-color .15s; }
.tab-btn:hover { color: var(--text); }
.tab-btn.active { color: var(--ks-600); border-bottom-color: var(--ks-500); }
.mb-3 { margin-bottom: 12px; }
.mb-2 { margin-bottom: 8px; }
.mt-2 { margin-top: 8px; }
.font-mono { font-family: ui-monospace, monospace; }
.text-sm { font-size: 13px; }
.section-label { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: var(--text-muted); }
.settings-grid { display: flex; gap: 12px; flex-wrap: wrap; }
.settings-grid .form-group { flex: 1; min-width: 150px; }
.settings-disabled { opacity: .45; pointer-events: none; }
.alert-rules { display: flex; flex-direction: column; gap: 6px; }
.alert-rule-row { display: flex; align-items: center; gap: 8px; padding: 6px 10px; background: var(--bg);
  border: 1px solid var(--border); border-radius: 6px; font-size: 13px; margin-bottom: 6px; }
.toggle-label { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; user-select: none; }
.toggle-label input { display: none; }
.toggle-track { position: relative; display: inline-block; width: 36px; height: 20px; background: #cbd5e1;
  border-radius: 999px; transition: background .2s; flex-shrink: 0; }
.toggle-label input:checked + .toggle-track { background: var(--ks-500); }
.toggle-thumb { position: absolute; top: 2px; left: 2px; width: 16px; height: 16px; background: #fff;
  border-radius: 50%; transition: left .2s; box-shadow: 0 1px 3px rgba(0,0,0,.2); }
.toggle-label input:checked + .toggle-track .toggle-thumb { left: 18px; }
.toggle-text { font-size: 12px; font-weight: 400; color: var(--text-muted); }
</style>
