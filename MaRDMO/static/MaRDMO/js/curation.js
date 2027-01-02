/* MaRDMO: the portal line of a tab of a MaRDI Portal item in RDMO's questionnaire (#241).

The tab of an item loaded from the MaRDI Portal is locked (MaRDMO.project.protection): RDMO greys the
loaded answers out (their "disabled"), and MaRDMO's server refuses changing them and adding others
(#468). The user switches curating an item on and off here. The pages come from MaRDMO's view
(MaRDMO.views.show_curation).

- Below the tab bar (below the review's line of #361, if the tab has one), a line says that the tab is
  a portal item and locked, with "Curate this item on the MaRDI Portal"; while curating, how many
  answers were changed or added, with "Stop curating".
- On a locked tab nothing can be added: no "Add answer", "Add block", "Copy block", and the questions
  without an answer are greyed out and cannot be used ("inert"; RDMO can disable stored answers only).
  The question that selects the item stays free. Additions from an import or an earlier version stay
  usable, so that the user can remove them; the line counts them, with "Restore the portal's state".
- Stopping after changes asks in the line: restore the portal's state (the loaded answers get what the
  portal says again, and are locked), or keep curating.
- After switching, the page is loaded again: RDMO shows the answers locked or free (it keeps the tab).
- RDMO's dialog for deleting the tab says that this deletes nothing on the portal.
- A row of a block whose answers are locked gets no "Remove block" (RDMO offers it for every row;
  MaRDMO's server would refuse the deletions).

The tab shown is the first number of RDMO's question-help-<set>-… elements (as in review.js). The page
is RDMO's React app: the script draws again when the page changes, and asks for the pages again after
the questionnaire saved an answer (the count of changes).

MaRDMO (its middleware or template tag) adds the script to the project page of a MaRDMO catalog, with
the URL of the project's portal pages (data-url), the address of portal items (data-item-url) and the
texts (data-texts). Without portal items it draws nothing.
*/
(function () {
  'use strict'

  var script = document.currentScript
  if (!script || !script.dataset.url) return

  var URL = script.dataset.url
  var ITEM_URL = script.dataset.itemUrl || ''
  var T = JSON.parse(script.dataset.texts || '{}')
  var PAGE = '.project-questionnaire-page'
  var VALUES = /\/api\/v1\/projects\/projects\/\d+\/values\//
  var REFRESH = 400 // ms after the last saved answer before the pages are asked for again

  var state = null // {pages}
  var asking = null // the page whose stopping waits for restore or keep: {page, changes}
  var error = ''
  var drawing = false
  var scheduled = false
  var refresh = null

  function text(name, values) {
    return (T[name] || name).replace(/\{(\w+)\}/g, function (all, key) {
      return values && values[key] !== undefined ? values[key] : all
    })
  }

  function element(tag, className, content) {
    var node = document.createElement(tag)
    if (className) node.className = className
    if (content !== undefined) node.textContent = content
    return node
  }

  function csrf() {
    var match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/)
    return match ? decodeURIComponent(match[1]) : ''
  }

  // The pages

  function load() {
    return window.fetch(URL, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(function (response) { return response.ok ? response.json() : null })
      .then(function (data) { state = data; schedule() })
      .catch(function () {})
  }

  function send(page, on, restore) {
    error = ''
    var body = new URLSearchParams()
    if (restore) body.append('restore', '1')
    return window.fetch(URL + encodeURIComponent(page.section) + '/' + page.page + '/' + (on ? 'on' : 'off') + '/', {
      method: 'POST', credentials: 'same-origin', body: body,
      headers: { Accept: 'application/json', 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest' }
    }).then(function (response) {
      if (response.status === 409) {
        return response.json().then(function (data) {
          asking = { section: page.section, page: page.page, changes: (data.changes || []).length }
          schedule()
        })
      }
      if (!response.ok) { error = text('failed'); schedule(); return }
      // RDMO shows the answers locked or free once it loads them again
      window.location.reload()
    }).catch(function () { error = text('failed'); schedule() })
  }

  // After the questionnaire saved, changed or deleted an answer, the count of changes may differ
  var originalFetch = window.fetch
  window.fetch = function (resource, options) {
    var result = originalFetch.apply(this, arguments)
    var method = ((options && options.method) || (resource && resource.method) || 'GET').toUpperCase()
    var address = typeof resource === 'string' ? resource : (resource && resource.url) || ''
    if (method !== 'GET' && VALUES.test(address)) {
      result.then(function () {
        clearTimeout(refresh)
        refresh = setTimeout(load, REFRESH)
      }, function () {})
    }
    return result
  }

  // Where the page is

  function rdmoPage() {
    var match = window.location.pathname.match(/\/questionnaire\/(\d+)\//)
    return match ? Number(match[1]) : null
  }

  function shownTab() {
    var help = document.querySelector(PAGE + ' [id^="question-help-"]')
    var match = help && help.id.match(/^question-help-(\d+)/)
    return match ? Number(match[1]) : null
  }

  function current() {
    var page = rdmoPage()
    var tab = shownTab()
    if (!state || !state.pages || page === null || tab === null) return null
    return state.pages.filter(function (entry) { return entry.rdmo_page === page && entry.page === tab })[0] || null
  }

  // Drawing

  // The tab's own question, which selects the item: its answers are at the tab itself, and the server
  // never locks them. It is a question of the page, not of a question set.
  function selectsItem(question) {
    return !question.closest('.project-questionnaire-questionset, .project-questionnaire-block')
      && !!question.querySelector('.react-select')
  }

  // Whether the question shows an answer the user may still remove (an addition), or RDMO's own lock
  function isAnswered(question) {
    if (question.querySelector('.react-select__single-value, .react-select__multi-value, input:checked')) return true
    return Array.prototype.some.call(question.querySelectorAll('input, textarea, select'), function (field) {
      if (field.closest('.react-select') || field.type === 'checkbox' || field.type === 'radio') return false
      return field.value !== ''
    })
  }

  // On a locked tab nothing can be added (interview.css hides the buttons)
  function lock() {
    var container = document.querySelector(PAGE)
    if (container) container.setAttribute('data-mardmo-locked-tab', '')
    document.querySelectorAll(PAGE + ' .project-questionnaire-question').forEach(function (question) {
      if (selectsItem(question) || isAnswered(question)) return
      question.querySelectorAll('.project-questionnaire-widgets').forEach(function (widgets) {
        widgets.setAttribute('inert', '')
        widgets.setAttribute('data-mardmo-empty', '')
      })
    })
    // A row whose answers are locked: no "Remove block"
    document.querySelectorAll(PAGE + ' .project-questionnaire-block').forEach(function (block) {
      if (block.querySelector('input:disabled, textarea:disabled, select:disabled')) {
        block.setAttribute('data-mardmo-locked', '')
      }
    })
  }

  function clear() {
    document.querySelectorAll('[data-mardmo-locked-tab]').forEach(function (node) {
      node.removeAttribute('data-mardmo-locked-tab')
    })
    document.querySelectorAll('[data-mardmo-empty]').forEach(function (node) {
      node.removeAttribute('data-mardmo-empty')
      node.removeAttribute('inert')
    })
    document.querySelectorAll('.mardmo-curation-bar, .mardmo-curation-notice').forEach(function (node) { node.remove() })
    document.querySelectorAll('[data-mardmo-locked]').forEach(function (node) {
      node.removeAttribute('data-mardmo-locked')
    })
  }

  function draw() {
    clear()
    var page = current()
    if (!page) return
    drawBar(page)
    if (!page.curate) lock()
    drawNotice(page)
  }

  function button(label, className, action) {
    var node = element('button', 'btn btn-sm flex-shrink-0 ' + className, label)
    node.type = 'button'
    node.addEventListener('click', function () { node.disabled = true; action() })
    return node
  }

  function drawBar(page) {
    var curating = page.curate
    var added = !curating && page.added > 0
    var bar = element('div', 'mardmo-curation-bar alert d-flex align-items-center gap-3 '
      + (curating ? 'alert-primary' : added ? 'alert-warning' : 'alert-secondary'))
    bar.setAttribute('role', 'status')
    bar.appendChild(element('i', 'bi ' + (curating ? 'bi-pencil-square' : 'bi-lock')))
    var message = element('div', 'flex-grow-1')
    var question = asking && asking.section === page.section && asking.page === page.page ? asking : null
    var parts = (question ? text('ask', { changes: question.changes })
      : text(curating ? 'curating' : added ? 'added' : 'locked', { added: page.added, changes: page.changes })).split('{qid}')
    parts.forEach(function (part, index) {
      if (index) {
        var link = element('a', '', page.qid)
        link.href = ITEM_URL + page.qid
        link.target = '_blank'
        link.rel = 'noopener'
        message.appendChild(link)
      }
      message.appendChild(document.createTextNode(part))
    })
    if (error) message.appendChild(element('div', 'text-danger', error))
    bar.appendChild(message)
    if (question) {
      bar.appendChild(button(text('restore'), 'btn-danger', function () { asking = null; send(page, false, true) }))
      bar.appendChild(button(text('keep'), 'btn-outline-secondary', function () { asking = null; schedule() }))
    } else if (curating) {
      bar.appendChild(button(text('stop'), 'btn-outline-secondary', function () { send(page, false, false) }))
    } else {
      if (added) {
        bar.appendChild(button(text('restore'), 'btn-outline-danger', function () { send(page, false, true) }))
      }
      bar.appendChild(button(text('curate'), 'btn-outline-primary', function () { send(page, true, false) }))
    }
    // Below the tab bar, and below the review's line of the tab
    var anchor = document.querySelector(PAGE + ' > .mardmo-review-bar') || document.querySelector(PAGE + ' > .sticky-top')
    if (anchor) {
      anchor.insertAdjacentElement('afterend', bar)
    } else {
      var container = document.querySelector(PAGE)
      if (container) container.insertBefore(bar, container.firstChild)
    }
  }

  // RDMO's dialog "Delete tab" names the tab in bold
  function drawNotice(page) {
    document.querySelectorAll('.modal.show .modal-body').forEach(function (body) {
      var named = Array.prototype.some.call(body.querySelectorAll('strong'), function (strong) {
        return strong.textContent.trim() === page.name
      })
      if (named && page.name) {
        body.insertBefore(element('p', 'mardmo-curation-notice alert alert-info', text('delete notice')),
          body.firstChild)
      }
    })
  }

  function schedule() {
    if (scheduled) return
    scheduled = true
    window.requestAnimationFrame(function () {
      scheduled = false
      drawing = true
      try { draw() } finally {
        // The observer sees the script's own changes after this frame: they are not RDMO's
        setTimeout(function () { drawing = false }, 0)
      }
    })
  }

  // MaRDMO's own elements: the portal line's, and the review's (review.js), which draws next to it
  function ours(node) {
    return node.nodeType === 1 && node.className && typeof node.className === 'string'
      && (node.className.indexOf('mardmo-curation') >= 0 || node.className.indexOf('mardmo-review') >= 0)
  }

  // RDMO shows its dialog a moment after inserting it ("show" is a class only): a drawing in between finds no
  // ".modal.show", and nothing else may change afterwards, so the class change of a dialog counts as a change too
  new MutationObserver(function (mutations) {
    if (drawing) return
    var changed = mutations.some(function (mutation) {
      if (mutation.type === 'attributes') {
        return mutation.target.classList && mutation.target.classList.contains('modal')
      }
      return Array.prototype.some.call(mutation.addedNodes, function (node) { return !ours(node) })
        || Array.prototype.some.call(mutation.removedNodes, function (node) { return !ours(node) })
    })
    if (changed) schedule()
  }).observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] })

  load()
})()
