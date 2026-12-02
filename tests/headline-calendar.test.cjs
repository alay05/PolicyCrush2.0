const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {test} = require('node:test');
const vm = require('node:vm');

function setup() {
  const handlers = {};
  const status = {textContent: ''};
  function button(text, draft = false, disabled = false) {
    return {textContent: text, disabled, dataset: {articleId: text, importUrl: '/headlines/add-to-calendar'},
      closest(selector) {
        if (selector === '.headline-calendar-action') return {querySelector: () => status};
        if (selector === '.mailchimp-draft-form') return draft ? {} : null;
        return this;
      }};
  }
  const calendar = button('Add to Calendar');
  const other = button('Other hearing');
  const added = button('Added to Calendar', false, true);
  const create = button('Create Mailchimp Draft →', true);
  const update = button('Update Mailchimp Draft →', true);
  let resolve, reject, requests = 0;
  const context = {
    document: {
      addEventListener(name, callback, capture) { handlers[name] = {callback, capture}; },
      querySelectorAll() { return [calendar, other, added, create, update]; },
      querySelector() { return {removeAttribute() {}}; },
    },
    fetch() { requests++; return new Promise((yes, no) => {resolve = yes; reject = no;}); },
  };
  vm.runInNewContext(readFileSync('static/headline-calendar.js', 'utf8'), context);
  return {calendar, other, added, create, update, handlers,
    click: (target = calendar) => handlers.click.callback({target}),
    resolve: (data) => resolve({ok: data.ok, json: async () => data}),
    reject: () => reject(new Error('Network failed')),
    requests: () => requests};
}

test('blocks create/update and form submission until import finishes; serializes imports', async () => {
  const page = setup();
  const pending = page.click();
  assert.equal(page.create.disabled, true);
  assert.equal(page.update.disabled, true);
  assert.equal(page.other.disabled, true);
  assert.equal(page.create.textContent, 'Waiting for calendar…');
  let prevented = false, stopped = false;
  const event = {target: {matches: () => true}, preventDefault() {prevented = true;}, stopImmediatePropagation() {stopped = true;}};
  assert.equal(page.handlers.submit.capture, true);
  page.handlers.submit.callback(event);
  assert.ok(prevented && stopped);
  await page.click(page.other);
  assert.equal(page.requests(), 1);
  page.resolve({ok: true});
  await pending;
  assert.equal(page.create.disabled, false);
  assert.equal(page.update.disabled, false);
  assert.equal(page.create.textContent, 'Create Mailchimp Draft →');
  assert.equal(page.other.disabled, false);
  assert.equal(page.calendar.disabled, true);
  assert.equal(page.added.disabled, true);
  prevented = false;
  page.handlers.submit.callback(event);
  assert.equal(prevented, false);
});

for (const failure of ['api', 'network']) {
  test(`restores draft actions and allows retry after ${failure} failure`, async () => {
    const page = setup();
    const pending = page.click();
    if (failure === 'api') page.resolve({ok: false, error: 'Import failed'});
    else page.reject();
    await pending;
    assert.equal(page.create.disabled, false);
    assert.equal(page.update.disabled, false);
    assert.equal(page.calendar.disabled, false);
    assert.equal(page.added.disabled, true);
    const retry = page.click();
    assert.equal(page.create.disabled, true);
    page.resolve({ok: true, deduped: true});
    await retry;
    assert.equal(page.create.disabled, false);
  });
}
