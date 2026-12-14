export type Theme = "light" | "dark";
export const THEME_KEY = "cp-theme";

/**
 * Inline script for <head>: applies the saved theme before the first paint, so a dark
 * user never sees a white flash. Light is the default when nothing is saved.
 */
export const THEME_BOOT_SCRIPT = `(function(){try{var t=localStorage.getItem("${THEME_KEY}");if(t==="dark"){var e=document.documentElement;e.dataset.theme="dark";e.style.colorScheme="dark";}}catch(e){}})();`;
