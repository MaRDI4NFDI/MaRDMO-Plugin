/* MaRDMO: tabs are made at once, with MaRDMO's name, in RDMO's questionnaire of a MaRDMO documentation.

A tab of a MaRDMO documentation is called by its section's prefix and its number (MM1, F4, QQK12:
MaRDMO.core.tabs); MaRDMO gives every tab answer that name when it is saved (MaRDMO.router), so a
name typed in RDMO's form is not taken.  So this script spares the form:

- "Add tab" (the plus of RDMO's tab bar, or the "+ <section>" button while the page has no tab) and
  "Copy tab" make the tab at once: the script fills RDMO's form with a placeholder and submits it
  while the form is hidden; RDMO then makes the tab as usual, and shows the name MaRDMO gave it.
  "Reuse answers" stays at hand as RDMO's own button of the tab bar.
- "Edit tab" is hidden: a tab keeps its name.

RDMO 3 (#406) keeps its forms in the page and shows one when its button is clicked: the form of the
action is the shown one (aria-hidden="false" from React, then Bootstrap's class show) whose submit button has the action's colour (Create:
btn-success, Copy: btn-info; PageHead of RDMO's questionnaire).  The buttons are told apart by their
icons, not by their labels, which are translated.

MaRDMO (its middleware or template tag) adds the script only to the project page of a MaRDMO catalog
with tab names (data-active).  If RDMO's form does not look as expected, or does not close, it is
shown as it is.  RDMO may empty the form's field after the script filled it (an answer saved at that
moment); the script then fills and submits it again.
*/
(function () {
  'use strict'

  var script = document.currentScript
  if (!script || script.dataset.active !== 'true') return

  var ID = 'mardmo-tabs'
  var WAIT = 3000 // ms RDMO's form may take to open after the click
  var SUBMITTING = 5000 // ms the hidden form may take to close before it is shown after all
  var STEP = 50 // ms between the looks at the form
  var STEADY = 50 // ms the placeholder must stay in the field before the form is submitted
  var RESUBMIT = 500 // ms after which a form RDMO kept open is submitted again
  var SHOWN_WAIT = 1500 // ms after which the form is submitted even if Bootstrap did not say it is shown
  var PLACEHOLDER = '…'
  // The forms Bootstrap has finished showing: one submitted while it fades in stays open (Bootstrap
  // ignores hide() during the transition), so the script submits only a form in here
  var shown = new WeakSet()
  document.addEventListener('shown.bs.modal', function (event) { shown.add(event.target) })
  document.addEventListener('hide.bs.modal', function (event) { shown.delete(event.target) })
  var pending = null // {kind: 'create' | 'copy', since}

  function busy(on) {
    document.documentElement.classList.toggle(ID + '-busy', on)
  }

  // The buttons of RDMO's tab bar (sticky above the page), and its button while the page has no tab
  var BAR = '.project-questionnaire-page .sticky-top > .d-flex > '
  var FIRST = '.project-questionnaire-page > .card-tile > .card-body > button.btn-outline-success'
  var SUBMIT = { create: '.btn-success', copy: '.btn-info' }

  function kindOf(target) {
    if (!target || !target.closest) return null
    if (target.closest(BAR + 'button.link.bi-plus-lg') || target.closest(FIRST)) return 'create'
    if (target.closest(BAR + 'button.link.bi-copy')) return 'copy'
    return null
  }

  // The value of a React input: through the native setter, so that React notices it
  function setValue(input, value) {
    var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
    setter.call(input, value)
    input.dispatchEvent(new Event('input', { bubbles: true }))
  }

  function giveUp() {
    pending = null
    busy(false)
  }

  // The shown form of the action *kind*: its name field, or null
  function formInput(kind) {
    var forms = document.querySelectorAll('.project-questionnaire-page .modal.show, .project-questionnaire-page .modal[aria-hidden="false"]')
    for (var index = 0; index < forms.length; index++) {
      var form = forms[index]
      if (!form.querySelector('.modal-footer ' + SUBMIT[kind])) continue
      return form.querySelector('.modal-body .form-group input.form-control[type="text"]')
    }
    return null
  }

  // The form of the pending action is there: fill and submit it until it closes
  function fill() {
    if (!pending) return
    var kind = pending.kind
    if (!formInput(kind)) {
      if (Date.now() - pending.since > WAIT) giveUp()
      return
    }
    pending = null
    drive(kind, Date.now())
  }

  /* Fill and submit RDMO's form until it closes (the tab is made).  RDMO may set the
     form's field to its initial value after the script filled it (an answer saved at
     that moment renders the interview again); then the field is filled again, and the
     form is submitted only once the placeholder has stayed.  If RDMO keeps the form
     open after a submit, it is submitted again.  It is submitted only once Bootstrap has
     shown it (shown.bs.modal).  After SUBMITTING ms the form is shown
     as it is. */
  function drive(kind, started) {
    var filledAt = 0
    var submittedAt = 0
    var timer = setInterval(function () {
      var input = formInput(kind)
      var now = Date.now()
      if (!input || now - started > SUBMITTING) {
        clearInterval(timer)
        busy(false)
        return
      }
      if (input.value !== PLACEHOLDER) {
        // A placeholder: MaRDMO gives the tab its name when it is saved
        setValue(input, PLACEHOLDER)
        filledAt = now
        submittedAt = 0
        return
      }
      if (now - filledAt < STEADY || (submittedAt && now - submittedAt < RESUBMIT)) return
      var modal = input.closest('.modal')
      if (!shown.has(modal) && now - started < SHOWN_WAIT) return
      var submit = modal.querySelector('.modal-footer ' + SUBMIT[kind])
      if (submit) {
        submit.click()
        submittedAt = now
      }
    }, STEP)
  }

  // The look (no "Edit tab", the hidden form): css/interview.css
  document.documentElement.classList.add(ID)

  document.addEventListener('click', function (event) {
    var kind = kindOf(event.target)
    if (!kind) return
    var current = pending = { kind: kind, since: Date.now() }
    busy(true)
    // No form after all: nothing stays hidden
    setTimeout(function () {
      if (pending === current) giveUp()
    }, WAIT)
  }, true)

  var scheduled = false
  new MutationObserver(function () {
    if (!pending || scheduled) return
    scheduled = true
    window.requestAnimationFrame(function () {
      scheduled = false
      fill()
    })
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['aria-hidden', 'class'] })
})()
