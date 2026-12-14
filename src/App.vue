<template>
  <!-- Login page: full-screen, no sidebar -->
  <router-view v-if="route.meta.public" />

  <!-- App shell with left sidebar -->
  <div v-else class="app-layout">
    <aside class="app-sidebar">

      <!-- Header -->
      <div class="sidebar-header">
        <img src="/logo.svg" alt="" width="30" height="30" style="flex-shrink:0;" />
        <div class="sidebar-brand">
          <div class="sidebar-brand-name">RSYSLOG Manager</div>
          <div class="sidebar-brand-sub">Log Management</div>
        </div>
      </div>

      <!-- Navigation -->
      <nav class="sidebar-nav">
        <router-link class="nav-link" to="/" exact>
          <svg class="nav-icon" viewBox="0 0 24 24">
            <path d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6"/>
          </svg>
          Dashboard
        </router-link>

        <router-link class="nav-link" to="/receiver">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M5 12h14M12 5l7 7-7 7"/>
          </svg>
          Receiver
        </router-link>

        <router-link class="nav-link" to="/my-hosts">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3"/>
            <path d="M9 21v-6a2 2 0 012-2h2a2 2 0 012 2v6"/>
          </svg>
          Meine Hosts
        </router-link>

        <router-link class="nav-link" to="/logs">
          <svg class="nav-icon" viewBox="0 0 24 24">
            <path d="M8 9l3 3-3 3m5 0h3M5 20h14a2 2 0 002-2V6a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"/>
          </svg>
          Logs
        </router-link>

        <router-link class="nav-link" to="/stats">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <line x1="18" y1="20" x2="18" y2="10"/>
            <line x1="12" y1="20" x2="12" y2="4"/>
            <line x1="6" y1="20" x2="6" y2="14"/>
          </svg>
          Monitoring
        </router-link>

        <router-link class="nav-link" to="/logfiles">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 7a2 2 0 012-2h14a2 2 0 012 2v10a2 2 0 01-2 2H5a2 2 0 01-2-2z"/>
            <path d="M8 2v3M16 2v3M3 11h18"/>
            <path d="M8 15h.01M12 15h.01M16 15h.01"/>
          </svg>
          Log-Dateien
        </router-link>

        <router-link class="nav-link" to="/manuals">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253"/>
          </svg>
          Handbücher
        </router-link>

        <template v-if="isAdmin">
          <hr class="sidebar-divider" />
          <div class="sidebar-section-label">Administration</div>

          <router-link class="nav-link" to="/config">
            <svg class="nav-icon" viewBox="0 0 24 24">
              <path d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/>
            </svg>
            Konfiguration
          </router-link>

          <router-link class="nav-link" to="/users">
            <svg class="nav-icon" viewBox="0 0 24 24">
              <path d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z"/>
            </svg>
            Benutzer
          </router-link>

          <router-link class="nav-link" to="/groups">
            <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2"/>
              <circle cx="9" cy="7" r="4"/>
              <path d="M23 21v-2a4 4 0 00-3-3.87M16 3.13a4 4 0 010 7.75"/>
            </svg>
            Gruppen
          </router-link>

          <router-link class="nav-link" to="/user-alerts">
            <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M18 8A6 6 0 006 8c0 7-3 9-3 9h18s-3-2-3-9"/>
              <path d="M13.73 21a2 2 0 01-3.46 0"/>
            </svg>
            Alerts-Verwaltung
          </router-link>

          <router-link class="nav-link" to="/audit">
            <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/>
              <polyline points="14 2 14 8 20 8"/>
              <line x1="16" y1="13" x2="8" y2="13"/>
              <line x1="16" y1="17" x2="8" y2="17"/>
              <polyline points="10 9 9 9 8 9"/>
            </svg>
            Audit-Log
          </router-link>

          <router-link class="nav-link" to="/syslogs">
            <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <rect x="2" y="3" width="20" height="14" rx="2"/>
              <path d="M8 21h8M12 17v4"/>
              <path d="M7 8h.01M7 12h.01M11 8l4 0M11 12l6 0"/>
            </svg>
            System-Logs
          </router-link>

          <router-link class="nav-link" to="/settings">
            <svg class="nav-icon" viewBox="0 0 24 24">
              <path d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z"/>
              <path d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/>
            </svg>
            Einstellungen
          </router-link>
        </template>
      </nav>

      <!-- Footer: user info + logout + help -->
      <div class="sidebar-footer">
        <div class="sidebar-user">
          <div class="sidebar-user-info" style="cursor:pointer;" @click="openProfileModal" title="Mein Profil">
            <div class="sidebar-username">{{ user?.username }}</div>
            <div class="sidebar-role">{{ user?.role }} <span style="font-size:9px;opacity:.5;">⚙</span></div>
          </div>
          <button class="btn-icon" :title="isDark ? 'Light Mode' : 'Dark Mode'" @click="toggleTheme">
            <svg viewBox="0 0 24 24">
              <path v-if="isDark" d="M12 3v1m0 16v1m9-9h-1M4 12H3m15.36 6.36l-.7-.7M6.34 6.34l-.7-.7m12.72 0l-.7.7M6.34 17.66l-.7.7M16 12a4 4 0 11-8 0 4 4 0 018 0z"/>
              <path v-else d="M21 12.79A9 9 0 1111.21 3 7 7 0 0021 12.79z"/>
            </svg>
          </button>
          <button class="btn-icon" title="Hilfe (F1)" @click="helpOpen = !helpOpen" style="font-size:15px;font-weight:700;">?</button>
          <button class="btn-icon" title="Abmelden" @click="logout">
            <svg viewBox="0 0 24 24">
              <path d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1"/>
            </svg>
          </button>
        </div>
      </div>
    </aside>

    <!-- ── Profil-Modal ───────────────────────────────────────────────────── -->
    <div v-if="showPwModal" class="pw-overlay" @click.self="closePwModal">
      <div class="pw-modal">
        <div class="pw-header">
          <div class="pw-identity">
            <div class="pw-avatar">{{ user?.username?.[0]?.toUpperCase() }}</div>
            <div>
              <div class="pw-identity-name">{{ user?.username }}</div>
              <span class="badge" :class="roleBadgeClass">{{ user?.role }}</span>
            </div>
          </div>
          <button class="pw-close" title="Schließen" @click="closePwModal">✕</button>
        </div>

        <div class="pw-tabs" role="tablist">
          <button v-for="t in profileTabs" :key="t.id" type="button" role="tab"
                  :aria-selected="profileTab === t.id"
                  :class="['pw-tab', { active: profileTab === t.id }]" @click="profileTab = t.id">
            {{ t.label }}<span v-if="t.id === 'alerts' && myAlerts.length" class="pw-tab-count">{{ myAlerts.length }}</span>
          </button>
        </div>

        <div class="pw-body">

          <!-- Profil -->
          <form v-if="profileTab === 'profile'" id="pw-form-profile" class="pw-pane" @submit.prevent="saveProfile">
            <div v-if="profileMsg" :class="['pw-alert', profileMsgType === 'error' ? 'pw-error' : 'pw-ok']">{{ profileMsg }}</div>
            <div class="pw-field">
              <label>E-Mail-Adresse</label>
              <input v-model="profileForm.email" type="email" class="form-input" placeholder="name@beispiel.de" />
              <span class="text-muted pw-hint">Empfänger für Alarm-Mails zu deinen Hosts und für deine eigenen Alerts.</span>
            </div>
          </form>

          <!-- Passwort -->
          <form v-else-if="profileTab === 'password'" id="pw-form-password" class="pw-pane" @submit.prevent="changePassword">
            <div v-if="pwMsg" :class="['pw-alert', pwMsgType === 'error' ? 'pw-error' : 'pw-ok']">{{ pwMsg }}</div>
            <div class="pw-field">
              <label>Aktuelles Passwort</label>
              <input v-model="pwForm.current" type="password" class="form-input" autocomplete="current-password" />
            </div>
            <div class="pw-grid">
              <div class="pw-field">
                <label>Neues Passwort</label>
                <input v-model="pwForm.next" type="password" class="form-input" autocomplete="new-password" />
              </div>
              <div class="pw-field">
                <label>Neues Passwort bestätigen</label>
                <input v-model="pwForm.confirm" type="password" class="form-input" autocomplete="new-password" />
              </div>
            </div>
          </form>

          <!-- Eigene Alerts -->
          <form v-else id="pw-form-alerts" class="pw-pane" @submit.prevent="addAlert">
            <div v-if="myAlerts.length" class="alert-list">
              <div v-for="a in myAlerts" :key="a.id" class="alert-row">
                <span class="alert-desc">
                  {{ alertDescription(a) }}
                  <span class="text-muted"> @ {{ a.hosts.length ? a.hosts.join(', ') : 'alle meine Hosts' }}</span>
                </span>
                <button type="button" class="btn-icon" title="Löschen" @click="deleteAlert(a.id)">✕</button>
              </div>
            </div>
            <div v-else class="text-muted text-sm">Keine eigenen Alerts eingerichtet.</div>

            <div class="pw-section-title">Neuer Alert</div>
            <div v-if="alertMsg" :class="['pw-alert', alertMsgType === 'error' ? 'pw-error' : 'pw-ok']">{{ alertMsg }}</div>
            <div class="pw-grid">
              <div class="pw-field">
                <label>Freitext (im Log-Inhalt)</label>
                <input v-model="newAlert.pattern" type="text" class="form-input" placeholder="z.B. Connection refused" />
              </div>
              <div class="pw-field">
                <label>Programm (optional)</label>
                <input v-model="newAlert.program" type="text" class="form-input" placeholder="z.B. sshd, kernel …" />
              </div>
              <div class="pw-field">
                <label>Mindest-Schweregrad (optional)</label>
                <select v-model.number="newAlert.min_severity" class="form-input">
                  <option :value="null">Kein Schweregrad-Filter</option>
                  <option v-for="(label, sev) in severityOptions" :key="sev" :value="Number(sev)">{{ label }}</option>
                </select>
              </div>
              <div class="pw-field">
                <label>Facility (optional)</label>
                <select v-model="newAlert.facility" class="form-input">
                  <option value="">Kein Facility-Filter</option>
                  <option v-for="f in facilityOptions" :key="f" :value="f">{{ f }}</option>
                </select>
              </div>
            </div>
            <div class="pw-field">
              <label>Hosts (leer = alle meine Hosts)</label>
              <div class="host-checkboxes">
                <label v-for="h in myHosts" :key="h" class="host-check">
                  <input type="checkbox" :value="h" v-model="newAlert.hosts" /> {{ h }}
                </label>
                <span v-if="!myHosts.length" class="text-muted pw-hint">Keine Hosts geladen.</span>
              </div>
            </div>
          </form>
        </div>

        <div class="pw-footer">
          <button type="button" class="btn btn-ghost" @click="closePwModal">Schließen</button>
          <button v-if="profileTab === 'profile'" type="submit" form="pw-form-profile" class="btn btn-primary" :disabled="profileSaving">
            {{ profileSaving ? 'Wird gespeichert…' : 'E-Mail speichern' }}
          </button>
          <button v-else-if="profileTab === 'password'" type="submit" form="pw-form-password" class="btn btn-primary" :disabled="pwSaving">
            {{ pwSaving ? 'Wird gespeichert…' : 'Passwort ändern' }}
          </button>
          <button v-else type="submit" form="pw-form-alerts" class="btn btn-primary" :disabled="addingAlert">
            {{ addingAlert ? 'Wird gespeichert…' : 'Alert hinzufügen' }}
          </button>
        </div>
      </div>
    </div>

    <main class="app-main">
      <div v-if="!connection.online" class="conn-banner">
        <span style="font-size:16px;">⚠️</span>
        <span>Verbindung zum Server unterbrochen — versuche erneut zu verbinden…</span>
      </div>
      <router-view />
    </main>

    <HelpPanel :open="helpOpen" @close="helpOpen = false" />
  </div>
</template>

<script setup lang="ts">
import { isDark, toggleTheme } from './theme';
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from './stores/auth';
import { useConnectionStore } from './stores/connection';
import { apiClient } from './api';
import HelpPanel from './components/HelpPanel.vue';

const route      = useRoute();
const router     = useRouter();
const auth       = useAuthStore();
const connection = useConnectionStore();

const user    = computed(() => auth.user);
const isAdmin = computed(() => auth.isAdmin);

// Regelmäßiger Health-Ping, damit das Verbindungsbanner auch auf Seiten ohne
// eigenes Polling (z.B. Konfiguration, Einstellungen) zuverlässig erkennt,
// wenn das Backend wieder erreichbar ist — nicht nur bei Interaktion.
let connectionPingTimer: ReturnType<typeof setInterval> | null = null;

async function logout() {
  await auth.signOut();
  router.push({ name: 'Login' });
}

// ── Help panel ─────────────────────────────────────────────────────────────
const helpOpen = ref(false);

function onGlobalKey(e: KeyboardEvent) {
  if (e.key === 'F1') { e.preventDefault(); helpOpen.value = !helpOpen.value; }
  if (e.key === '?' && !(e.target instanceof HTMLInputElement) && !(e.target instanceof HTMLTextAreaElement)) {
    helpOpen.value = !helpOpen.value;
  }
}

onMounted(() => {
  document.addEventListener('keydown', onGlobalKey);
  connectionPingTimer = setInterval(() => {
    apiClient.get('/health').catch(() => {});
  }, 15000);
});
onUnmounted(() => {
  document.removeEventListener('keydown', onGlobalKey);
  if (connectionPingTimer) clearInterval(connectionPingTimer);
});

// ── Profile / password modal ───────────────────────────────────────────────
const showPwModal = ref(false);
type ProfileTab = 'profile' | 'password' | 'alerts';
const profileTabs: { id: ProfileTab; label: string }[] = [
  { id: 'profile', label: 'Profil' },
  { id: 'password', label: 'Passwort' },
  { id: 'alerts', label: 'Meine Alerts' },
];
const profileTab = ref<ProfileTab>('profile');

const roleBadgeClass = computed(() => ({
  admin: 'badge-blue', operator: 'badge-yellow', viewer: 'badge-gray',
}[user.value?.role ?? ''] ?? 'badge-gray'));

// Profile (email)
const profileSaving  = ref(false);
const profileMsg     = ref('');
const profileMsgType = ref<'success' | 'error'>('success');
const profileForm    = reactive({ email: '' });

async function openProfileModal() {
  showPwModal.value = true;
  profileTab.value = 'profile';
  profileMsg.value = '';
  alertMsg.value = '';
  try {
    const [profileRes, hostsRes] = await Promise.all([
      apiClient.get('/users/me'),
      apiClient.get('/settings/hosts'),
    ]);
    profileForm.email = profileRes.data.email ?? '';
    myHosts.value = (hostsRes.data as { name: string }[]).map(h => h.name).sort();
  } catch { /* ignore — modal still opens */ }
  await loadMyAlerts();
}

// ── Eigene Alerts (Freitext / Schweregrad / Facility / Programm pro Host) ────
interface MyAlert {
  id: string; pattern: string; min_severity: number | null;
  facility: string; program: string; hosts: string[];
}

const myAlerts    = ref<MyAlert[]>([]);
const myHosts     = ref<string[]>([]);
const addingAlert = ref(false);
const alertMsg     = ref('');
const alertMsgType = ref<'success' | 'error'>('success');
const newAlert = reactive<{
  pattern: string; min_severity: number | null; facility: string; program: string; hosts: string[];
}>({
  pattern: '', min_severity: null, facility: '', program: '', hosts: [],
});

// 0=emerg .. 7=debug, wie SEVERITY_LABELS im Backend (settings.py)
const severityOptions: Record<number, string> = {
  0: 'Emergency', 1: 'Alert', 2: 'Critical', 3: 'Error',
  4: 'Warning', 5: 'Notice', 6: 'Info', 7: 'Debug',
};
function severityLabel(sev: number | null) {
  return sev === null ? '' : severityOptions[sev] ?? String(sev);
}

// Gleiche Liste wie das Facility-Filter-Dropdown in LogsView.vue
const facilityOptions = [
  'kern', 'user', 'mail', 'daemon', 'auth', 'syslog', 'lpr', 'news', 'cron',
  'local0', 'local1', 'local2', 'local3', 'local4', 'local5', 'local6', 'local7',
];

function alertDescription(a: MyAlert): string {
  const parts: string[] = [];
  if (a.pattern) parts.push(`Text "${a.pattern}"`);
  if (a.min_severity !== null) parts.push(`ab ${severityLabel(a.min_severity)}`);
  if (a.facility) parts.push(`Facility ${a.facility}`);
  if (a.program) parts.push(`Programm "${a.program}"`);
  return parts.join(' + ');
}

async function loadMyAlerts() {
  try {
    const res = await apiClient.get('/users/me/alerts');
    myAlerts.value = res.data;
  } catch { /* ignore */ }
}

async function addAlert() {
  alertMsg.value = '';
  if (!newAlert.pattern.trim() && newAlert.min_severity === null && !newAlert.facility && !newAlert.program.trim()) {
    alertMsg.value = 'Mindestens eines von Freitext, Schweregrad, Facility oder Programm angeben.';
    alertMsgType.value = 'error';
    return;
  }
  addingAlert.value = true;
  try {
    await apiClient.post('/users/me/alerts', { ...newAlert });
    newAlert.pattern = ''; newAlert.min_severity = null;
    newAlert.facility = ''; newAlert.program = ''; newAlert.hosts = [];
    await loadMyAlerts();
    alertMsg.value = 'Alert gespeichert.';
    alertMsgType.value = 'success';
    setTimeout(() => { alertMsg.value = ''; }, 3000);
  } catch (e: any) {
    alertMsg.value = e.response?.data?.detail ?? 'Fehler beim Speichern.';
    alertMsgType.value = 'error';
  } finally {
    addingAlert.value = false;
  }
}

async function deleteAlert(id: string) {
  try {
    await apiClient.delete(`/users/me/alerts/${id}`);
    await loadMyAlerts();
  } catch { /* ignore */ }
}

async function saveProfile() {
  profileMsg.value = '';
  profileSaving.value = true;
  try {
    await apiClient.put('/users/me/profile', { email: profileForm.email });
    profileMsg.value = 'E-Mail gespeichert.';
    profileMsgType.value = 'success';
    setTimeout(() => { profileMsg.value = ''; }, 3000);
  } catch (e: any) {
    profileMsg.value = e.response?.data?.detail ?? 'Fehler beim Speichern.';
    profileMsgType.value = 'error';
  } finally {
    profileSaving.value = false;
  }
}

// Password change
const pwSaving  = ref(false);
const pwMsg     = ref('');
const pwMsgType = ref<'success' | 'error'>('success');
const pwForm    = reactive({ current: '', next: '', confirm: '' });

function closePwModal() {
  showPwModal.value = false;
  pwMsg.value = ''; pwForm.current = ''; pwForm.next = ''; pwForm.confirm = '';
  profileMsg.value = '';
}

async function changePassword() {
  pwMsg.value = '';
  if (!pwForm.current || !pwForm.next) {
    pwMsg.value = 'Alle Felder ausfüllen.'; pwMsgType.value = 'error'; return;
  }
  if (pwForm.next !== pwForm.confirm) {
    pwMsg.value = 'Passwörter stimmen nicht überein.'; pwMsgType.value = 'error'; return;
  }
  if (pwForm.next.length < 6) {
    pwMsg.value = 'Passwort muss mindestens 6 Zeichen haben.'; pwMsgType.value = 'error'; return;
  }
  pwSaving.value = true;
  try {
    await apiClient.put('/users/me/password', {
      current_password: pwForm.current,
      new_password: pwForm.next,
    });
    pwMsg.value = 'Passwort erfolgreich geändert.'; pwMsgType.value = 'success';
    setTimeout(closePwModal, 1500);
  } catch (e: any) {
    pwMsg.value = e.response?.data?.detail ?? 'Fehler beim Ändern des Passworts.';
    pwMsgType.value = 'error';
  } finally {
    pwSaving.value = false;
  }
}
</script>

<style scoped>
/* Profil-Modal */
.pw-overlay { position: fixed; inset: 0; background: rgba(0,0,0,.45);
  display: flex; align-items: center; justify-content: center; z-index: 200; }
.pw-modal { background: var(--surface); border-radius: 10px; width: 720px; max-width: 95vw;
  height: 620px; max-height: 90vh; display: flex; flex-direction: column;
  box-shadow: 0 20px 60px rgba(0,0,0,.25); }
.pw-header { display: flex; justify-content: space-between; align-items: center; padding: 14px 20px; }
.pw-close { background: none; border: none; cursor: pointer; font-size: 18px; opacity: .5; color: var(--text); }
.pw-close:hover { opacity: 1; }
.pw-tabs { display: flex; gap: 4px; padding: 0 20px; border-bottom: 1px solid var(--border); }
.pw-tab { background: none; border: none; border-bottom: 2px solid transparent; margin-bottom: -1px;
  padding: 8px 14px; font-size: 13px; font-weight: 600; color: var(--text-muted); cursor: pointer; }
.pw-tab:hover { color: var(--text); }
.pw-tab.active { color: var(--text); border-bottom-color: var(--ks-500); }
.pw-tab-count { margin-left: 6px; font-size: 11px; padding: 0 6px; border-radius: 9px; background: var(--border-soft); }
.pw-body { flex: 1; min-height: 0; overflow-y: auto; padding: 18px 20px; }
.pw-pane { display: flex; flex-direction: column; gap: 14px; }
.pw-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; }
.pw-field { display: flex; flex-direction: column; gap: 4px; font-size: 13px; min-width: 0; }
.pw-field label { font-weight: 500; }
.pw-hint { font-size: 12px; }
.pw-footer { display: flex; justify-content: flex-end; gap: 8px;
  padding: 12px 20px; border-top: 1px solid var(--border); }
.pw-alert { padding: 8px 12px; border-radius: 6px; font-size: 12px; }
.pw-ok    { background: #dcfce7; color: #166534; }
.pw-error { background: #fee2e2; color: #991b1b; }

/* Connection-lost banner */
.conn-banner { display: flex; align-items: center; gap: 10px; padding: 10px 16px;
  margin-bottom: 16px; background: #fee2e2; border: 1.5px solid #ef4444; border-radius: 8px;
  font-size: 13px; color: #991b1b; position: sticky; top: 0; z-index: 50; }

.pw-identity { display:flex; align-items:center; gap:12px; }
.pw-avatar { background: var(--ks-500); color: #fff; border-radius: 50%; width: 36px; height: 36px;
  display:flex; align-items:center; justify-content:center; font-weight:700; font-size:16px; flex-shrink:0; }
.pw-identity-name { font-weight: 600; font-size: 14px; margin-bottom: 3px; }
.pw-section-title { font-size: 11px; font-weight: 700; color: var(--text-muted); text-transform: uppercase;
  letter-spacing: .06em; padding-top: 12px; border-top: 1px solid var(--border); }

/* Eigene Alerts */
.alert-list { display: flex; flex-direction: column; gap: 6px; }
.alert-row { display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 6px 10px; background: var(--bg); border: 1px solid var(--border); border-radius: 6px; font-size: 12px; }
.alert-desc { flex: 1; }
.alert-row .btn-icon { color: var(--text-muted); }
.alert-row .btn-icon:hover { color: var(--text); }
.host-checkboxes { display: flex; flex-wrap: wrap; gap: 6px 14px; max-height: 120px; overflow-y: auto;
  padding: 8px 10px; border: 1px solid var(--border); border-radius: 6px; }
.host-check { display: flex; align-items: center; gap: 4px; font-size: 12px; font-weight: 400; }
</style>
