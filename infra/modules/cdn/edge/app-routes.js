// The app distribution's viewer-request function (ticket #101): the single-page-app
// fallback. A screen's path (/people, a refresh on /sign-in) has no file extension, so
// CloudFront fetches /index.html instead and the app's router draws the screen. Paths
// with an extension (assets, /config.json) and everything under /api keep their own
// path, so a missing file or an API error still returns its real status. Ceremony
// Assets (/ceremony-assets/..., Spec 3.2) have their own cache behaviour without this
// function; they are passed through here too, so an asset is never answered by a screen.
//
// Runs on CloudFront Functions (cloudfront-js-2.0), and as plain Node in
// app-routes.test.mjs. Keep it under 10 KB and import no modules.

function handler(event) {
  var request = event.request;
  var uri = request.uri || "/";
  if (uri === "/api" || uri.indexOf("/api/") === 0) return request;
  if (uri.indexOf("/ceremony-assets/") === 0) return request;
  var last = uri.substring(uri.lastIndexOf("/") + 1);
  if (last.indexOf(".") === -1) request.uri = "/index.html";
  return request;
}

if (typeof module !== "undefined" && module.exports) module.exports = { handler: handler };
