<template>
  <div>
    <div class="page-header">
      <div class="page-header-title">
        <h1>Alerts-Verwaltung</h1>
        <p>Persönliche Freitext-/Schweregrad-Alerts aller Benutzer einsehen und verwalten</p>
      </div>
      <button class="btn btn-primary btn-sm" @click="openCreate">+ Neuer Alert</button>
    </div>

    <div v-if="message" :class="['alert', msgType === 'error' ? 'alert-error' : 'alert-success']">{{ message }}</div>

    <div class="card">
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
import { apiClient } from '../api';

interface AdminAlert {
  id: string; username: string; pattern: string; min_severity: number | null;
  facility: string; program: string; hosts: string[];
}
interface UserRef { username: string; email: string; }
interface HostRef { name: string; display_name: string; ip: string; }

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
  const [a, u, h] = await Promise.all([
    apiClient.get('/user-alerts'),
    apiClient.get('/users'),
    apiClient.get('/settings/hosts'),
  ]);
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
</style>
