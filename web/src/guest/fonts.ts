// The Kannada, Tamil and Devanagari faces (Noto Sans, weights 400 and 600, script subsets only),
// bundled by Vite and served from the app's own origin. Imported by Guest pages (GuestFrame) and by
// the staff translation edit screen, so correctors see the same glyphs Guests do. Use the
// `.guest-text` class (index.css) on the element that shows the text.
import "@fontsource/noto-sans-kannada/kannada-400.css";
import "@fontsource/noto-sans-kannada/kannada-600.css";
import "@fontsource/noto-sans-tamil/tamil-400.css";
import "@fontsource/noto-sans-tamil/tamil-600.css";
import "@fontsource/noto-sans-devanagari/devanagari-400.css";
import "@fontsource/noto-sans-devanagari/devanagari-600.css";
