export type Theme = "light" | "dark";
export const THEME_KEY = "cp-theme";

/**
 * Both themes put content on light surfaces, so the page always declares "only light"
 * (this also keeps Chrome's forced dark mode from inverting it).
 *
 * Inline script for <head>: applies the saved theme before the first paint, so a dark
 * user never sees a white flash. Light is the default when nothing is saved.
 */
export const THEME_BOOT_SCRIPT = `(function(){try{var t=localStorage.getItem("${THEME_KEY}");if(t==="dark"){var e=document.documentElement;e.dataset.theme="dark";}}catch(e){}})();`;
