// Light/dark: toggled by button, remembered in the browser.
// Ohne eigene Wahl gilt die Einstellung des Betriebssystems.
import { ref } from 'vue';

const KEY = 'rsm_theme';
const system = window.matchMedia('(prefers-color-scheme: dark)');

export const isDark = ref(false);

function apply() {
  const stored = localStorage.getItem(KEY);
  isDark.value = stored ? stored === 'dark' : system.matches;
  document.documentElement.classList.toggle('dark', isDark.value);
}

export function toggleTheme() {
  localStorage.setItem(KEY, isDark.value ? 'light' : 'dark');
  apply();
}

export function initTheme() {
  apply();
  system.addEventListener('change', apply);
  window.addEventListener('storage', apply);
}
