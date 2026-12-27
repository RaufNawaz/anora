// The page's base URL and keyboard shortcuts, read from this script's own tag (theme/main.html): the theme wrote them
// in an inline script, which the page's Content-Security-Policy does not allow. base.js and the search read the two
// globals.
var base_url = document.currentScript.dataset.baseUrl,
    shortcuts = JSON.parse(document.currentScript.dataset.shortcuts);
