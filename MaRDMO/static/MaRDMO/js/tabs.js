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
*/
(function () {
  'use strict'

  var script = document.currentScript
  if (!script || script.dataset.active !== 'true') return

  var ID = 'mardmo-tabs'
  var WAIT = 3000 // ms the hidden form may take to close before it is shown after all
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

  // The form of the pending action is there: fill and submit it
  function fill() {
    if (!pending) return
    var input = document.getElementById('interview-page-tabs-modal-form-title')
    if (!input) {
      if (Date.now() - pending.since > WAIT) giveUp()
      return
    }
    var modal = input.closest('.modal')
    var submit = modal && modal.querySelector(pending.kind === 'create' ? '.btn-success' : '.btn-info')
    if (!submit) return giveUp()
    pending = null
    // A placeholder: MaRDMO gives the tab its name when it is saved
    setValue(input, '…')
    window.requestAnimationFrame(function () {
      submit.click()
      // Shown after all if the form is still there (e.g. RDMO refused it)
      setTimeout(function () {
        if (document.getElementById('interview-page-tabs-modal-form-title')) busy(false)
      }, WAIT)
      watchClose()
    })
  }

  function watchClose() {
    var started = Date.now()
    var timer = setInterval(function () {
      if (!document.getElementById('interview-page-tabs-modal-form-title') || Date.now() - started > WAIT) {
        clearInterval(timer)
        busy(false)
      }
    }, 50)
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
