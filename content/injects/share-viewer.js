// This small controller loads before both the native slide renderer and the
// React thumbnails. Isolate author-supplied HTML in public share views while
// letting charts and animations run. v0.5.1 uses 1280x720 fallback sizing
// when the parent cannot inspect a frame's document.
if (ctx.request.method !== 'GET' || ctx.request.path !== '/static/js/pages/project/presentation.js' || ctx.status !== 200) return;
const guard = `(function () {
  if (!location.pathname.startsWith('/share/')) return;
  const create = document.createElement;
  document.createElement = function (tag, ...options) {
    const element = create.call(this, tag, ...options);
    if (String(tag).toLowerCase() === 'iframe') element.setAttribute('sandbox', 'allow-scripts');
    return element;
  };
})();\n`;
try {
  const controller = ctx.body.getText({ max_bytes: 524288 });
  ctx.body.set(guard + controller, { content_type: 'application/javascript; charset=utf-8' });
} catch {
  ctx.response.send(503, 'Presentation controller unavailable', { content_type: 'text/plain' });
}
