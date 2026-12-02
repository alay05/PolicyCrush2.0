// Successful imports add a calendar download to the newsletter content.
let calendarImportPending = false;

// Capture submission before the form's confirmation/upload handler runs.
document.addEventListener('submit', (event) => {
  if (calendarImportPending && event.target.matches('.mailchimp-draft-form')) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }
}, true);

document.addEventListener('click', async (event) => {
  const button = event.target.closest('.headline-calendar-button');
  if (!button || button.disabled || calendarImportPending) return;
  const status = button.closest('.headline-calendar-action').querySelector('.headline-calendar-status');
  calendarImportPending = true;
  // Serialize imports to avoid concurrent writes to the same review session.
  const pausedButtons = Array.from(document.querySelectorAll(
    '.headline-calendar-button, .mailchimp-draft-form button[type="submit"]'
  )).filter((other) => other !== button).map((other) => {
    const previous = {button: other, disabled: other.disabled, text: other.textContent};
    other.disabled = true;
    if (other.closest('.mailchimp-draft-form')) other.textContent = 'Waiting for calendar…';
    return previous;
  });
  button.disabled = true;
  button.textContent = 'Adding…';
  status.textContent = '';
  try {
    const response = await fetch(button.dataset.importUrl, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({id: button.dataset.articleId}),
    });
    const data = await response.json();
    if (!response.ok || !data.ok) {
      throw new Error(data.error || 'Check the calendar before retrying.');
    }
    button.textContent = data.deduped ? 'Already in Calendar' : 'Added to Calendar';
    status.textContent = 'Calendar download included in newsletter.';
    document.querySelector('[data-update-draft]')?.removeAttribute('hidden');
  } catch (error) {
    button.disabled = false;
    button.textContent = 'Add to Calendar';
    status.textContent = `Could not add event. ${error instanceof SyntaxError || error instanceof TypeError ? 'Check the calendar before retrying.' : error.message}`;
  } finally {
    calendarImportPending = false;
    pausedButtons.forEach((previous) => {
      previous.button.disabled = previous.disabled;
      previous.button.textContent = previous.text;
    });
  }
});
