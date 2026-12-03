import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const inject = new Function('ctx', readFileSync(new URL('../content/injects/share-viewer.js', import.meta.url), 'utf8'));
// Both the v0.5.1 presentation controller and React thumbnails create their
// frames via document.createElement before assigning srcdoc.
const native = `
  const frame = document.createElement('iframe');
  frame.srcdoc = '<p>Presentation</p>';
  const thumb = document.createElement('iframe');
  thumb.setAttribute('srcdoc', '<p>Preview</p>');
  const other = document.createElement('div');
`;
function script(status = 200) {
  let body = native;
  inject({
    request: { path: '/static/js/pages/project/presentation.js', method: 'GET' }, status,
    body: { getText: () => body, set: value => { body = value; } },
    headers: new Headers({ 'Content-Type': 'text/javascript' }),
  });
  return body;
}
function created(path) {
  const elements = [];
  const document = { createElement(tag) {
    const attributes = {};
    const element = { tag, attributes, setAttribute(name, value) { attributes[name] = value; } };
    elements.push(element); return element;
  } };
  vm.runInNewContext(script(), { document, location: { pathname: path } });
  return elements;
}

test('shared active, preloaded, and thumbnail frames use an opaque origin with slide scripts enabled', () => {
  const [slide, thumbnail, layout] = created('/share/opaque-token');
  assert.equal(slide.attributes.sandbox, 'allow-scripts');
  assert.equal(thumbnail.attributes.sandbox, 'allow-scripts');
  assert.equal(layout.attributes.sandbox, undefined);
  assert.equal(slide.srcdoc, '<p>Presentation</p>');
  assert.equal(thumbnail.attributes.srcdoc, '<p>Preview</p>');
});
test('private presentations and non-content responses keep their native behavior', () => {
  assert.equal(created('/projects/p/presentation')[0].attributes.sandbox, undefined);
  assert.equal(script(304), native);
});
