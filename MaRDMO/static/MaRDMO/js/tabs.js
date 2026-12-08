/* MaRDMO: tabs are made at once, with MaRDMO's name, in RDMO's interview of a MaRDMO documentation.

A tab of a MaRDMO documentation is called by its section's prefix and its number (MM1, F4, QQK12:
MaRDMO.core.tabs); MaRDMO gives every tab answer that name when it is saved (MaRDMO.router), so a
name typed in RDMO's form is not taken.  So this script spares the form:

- "+ <section>" (RDMO's add-set link, or its button while the page has no tab) and "Copy tab" make
  the tab at once: the script fills RDMO's form with a placeholder and submits it while the form is
  hidden; RDMO then makes the tab as usual, and shows the name MaRDMO gave it.  "Reuse answers" of
  the form stays at hand as RDMO's own button on the new tab.
- "Edit tab" is hidden: a tab keeps its name.

MaRDMO's middleware adds the script only to the interview of a MaRDMO catalog with tab names
(data-active).  If RDMO's form does not look as expected, or does not close, it is shown as it is.
RDMO may empty the form's field after the script filled it (an answer saved at that moment); the
script then fills and submits it again.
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
  var PLACEHOLDER = '…'
  var pending = null // {kind: 'create' | 'copy', since}

  function addStyle() {
    if (document.getElementById(ID + '-style')) return
    var style = document.createElement('style')
    style.id = ID + '-style'
    style.textContent =
      // A tab keeps its name: no "Edit tab"
      '.interview-page-tabs-buttons .fa-pencil { display: none !important; }' +
      // RDMO's form while the script fills it in
      'html.' + ID + '-busy .modal, html.' + ID + '-busy .modal-backdrop { opacity: 0 !important; }'
    document.head.appendChild(style)
  }

  function busy(on) {
    document.documentElement.classList.toggle(ID + '-busy', on)
  }

  function kindOf(target) {
    if (!target || !target.closest) return null
    if (target.closest('.interview-page-tabs a.add-set')) return 'create'
    if (target.closest('.interview-page-tabs > button.btn-success')) return 'create'
    if (target.closest('.interview-page-tabs-buttons button.fa-copy')) return 'copy'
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

  function formInput() {
    return document.getElementById('interview-page-tabs-modal-form-title')
  }

  // The form of the pending action is there: fill and submit it until it closes
  function fill() {
    if (!pending) return
    var input = formInput()
    if (!input) {
      if (Date.now() - pending.since > WAIT) giveUp()
      return
    }
    var modal = input.closest('.modal')
    var kind = pending.kind
    if (!(modal && modal.querySelector(kind === 'create' ? '.btn-success' : '.btn-info'))) return giveUp()
    pending = null
    drive(kind, Date.now())
  }

  /* Fill and submit RDMO's form until it closes (the tab is made).  RDMO may set the
     form's field to its initial value after the script filled it (an answer saved at
     that moment renders the interview again); then the field is filled again, and the
     form is submitted only once the placeholder has stayed.  If RDMO keeps the form
     open after a submit, it is submitted again.  After SUBMITTING ms the form is shown
     as it is. */
  function drive(kind, started) {
    var filledAt = 0
    var submittedAt = 0
    var timer = setInterval(function () {
      var input = formInput()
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
      var submit = input.closest('.modal').querySelector(kind === 'create' ? '.btn-success' : '.btn-info')
      if (submit) {
        submit.click()
        submittedAt = now
      }
    }, STEP)
  }

  addStyle()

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
  }).observe(document.body, { childList: true, subtree: true })
})()
