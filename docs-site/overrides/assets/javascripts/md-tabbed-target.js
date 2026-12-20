// The theme's inline "open the tab the address names" script as a file (#152).
var target = document.getElementById(location.hash.slice(1));
target && target.name && (target.checked = target.name.startsWith("__tabbed_"));
