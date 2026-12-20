// The theme's inline `__md_scope` script as a file (the docs site allows no inline script, #152).
// The scope is the site's base URL: the folder that holds assets/, two levels above this file.
__md_scope = new URL("../..", document.currentScript ? document.currentScript.src : location.href),
  __md_hash = (e) => [...e].reduce((e, _) => (e << 5) - e + _.charCodeAt(0), 0),
  __md_get = (e, _ = localStorage, t = __md_scope) => JSON.parse(_.getItem(t.pathname + "." + e)),
  __md_set = (e, _, t = localStorage, a = __md_scope) => {
    try {
      t.setItem(a.pathname + "." + e, JSON.stringify(_));
    } catch (e) {}
  };
