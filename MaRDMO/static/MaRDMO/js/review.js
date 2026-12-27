/* MaRDMO: the review of imported answers in RDMO's questionnaire (#361).

Answers imported with a provenance block rest on a source: stated in it, or inferred from it. The user
checks them tab by tab and confirms each tab before anything reaches the MaRDI Portal. The review
comes from MaRDMO's view (MaRDMO.views.show_review, MaRDMO.exchange.review): the tabs with such
answers, their claims, and where RDMO's questionnaire shows each answer.

- A question with an imported answer gets a badge beside RDMO's "Help", in the style of MaRDMO's
  badges in the dropdowns: a notebook and the basis, "stated" (MaRDI blue) or "inferred" (yellow),
  grey once the tab is confirmed; only the icon in a question narrower than the page, whose text
  would else be squeezed. A claim on several questions (a relation of a block row and its item) has
  one badge, on its first question. The badge opens a box below the question, as RDMO's help does: the basis, the quote with its page and place in the
  source, or the reason of an inference, and who produced the answers.
- An inferred answer of a tab not yet confirmed is marked without a click (a yellow line at its
  side; along the whole block row for a claim on several questions of the row).
- Below the tab bar, a bar says how many answers of the tab rest on the source, with "I checked this
  tab"; once confirmed, who confirmed and when, with "Undo".
- The tabs of the page that still need checking get a dot in RDMO's tab bar.

RDMO 3 gives each question the element question-help-<set>-[<questionset>-]<question>; the review
names the question and the set of each answer (MaRDMO.exchange.review._places). The tab shown is the
first number of those elements. The page is RDMO's React app: the script draws again when the page
changes, and asks for the review again after the questionnaire saved an answer (a changed answer is
the user's own and drops out of the review).

MaRDMO (its middleware or template tag) adds the script to the project page of a MaRDMO catalog, with
the URL of the project's review (data-url) and the texts (data-texts). Without imported answers it
draws nothing.
*/
(function () {
  'use strict'

  var script = document.currentScript
  if (!script || !script.dataset.url) return

  var URL = script.dataset.url
  var T = JSON.parse(script.dataset.texts || '{}')
  var PAGE = '.project-questionnaire-page'
  var VALUES = /\/api\/v1\/projects\/projects\/\d+\/values\//
  var REFRESH = 400 // ms after the last saved answer before the review is asked for again

  var state = null // the review: {pages, pending}
  var open = new Set() // the questions whose source box is open (their help element's ID)
  var error = '' // the message of a confirmation that failed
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

  // The review

  function load() {
    return window.fetch(URL, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(function (response) { return response.ok ? response.json() : null })
      .then(function (data) { state = data; schedule() })
      .catch(function () {})
  }

  function send(page, action) {
    error = ''
    return window.fetch(URL + encodeURIComponent(page.section) + '/' + page.page + '/' + action + '/', {
      method: 'POST', credentials: 'same-origin',
      headers: { Accept: 'application/json', 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest' }
    }).then(function (response) {
      if (!response.ok) error = text('failed')
      return load()
    }).catch(function () { error = text('failed'); schedule() })
  }

  // After the questionnaire saved, changed or deleted an answer, the review may have changed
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

  function questionsOf(place) {
    var pattern = new RegExp('^question-help-' + place.set + '(?:-\\d+)?-' + place.question + '$')
    return Array.prototype.filter.call(
      document.querySelectorAll(PAGE + ' [id^="question-help-' + place.set + '-"]'),
      function (help) { return pattern.test(help.id) }
    ).map(function (help) { return help.closest('.project-questionnaire-question') }).filter(Boolean)
  }

  // Drawing

  function clear() {
    document.querySelectorAll('.mardmo-review-bar, .mardmo-review-source, .mardmo-review-box')
      .forEach(function (node) { node.remove() })
    document.querySelectorAll('.mardmo-review-inferred').forEach(function (node) {
      node.classList.remove('mardmo-review-inferred')
    })
    document.querySelectorAll('[data-mardmo-review]').forEach(function (node) {
      node.removeAttribute('data-mardmo-review')
    })
  }

  function draw() {
    clear()
    var page = rdmoPage()
    if (!state || !state.pages || page === null) return
    var pages = state.pages.filter(function (entry) { return entry.rdmo_page === page })
    if (!pages.length) return
    var tab = shownTab()
    var names = {}
    pages.forEach(function (entry) { if (!entry.confirmed) names[entry.name] = true })
    document.querySelectorAll(PAGE + ' .sticky-top .nav-link').forEach(function (link) {
      if (names[link.getAttribute('title')]) {
        link.setAttribute('data-mardmo-review', 'pending')
        link.setAttribute('aria-description', text('tab pending'))
      }
    })
    var current = pages.filter(function (entry) { return entry.page === tab })[0]
    if (!current) return
    drawBar(current)
    // One badge per claim, on the first of its questions; an inferred claim of several questions of
    // one block row (a relation and its item) is marked along the row
    var anchors = new Map()
    current.claims.forEach(function (claim) {
      var found = []
      claim.places.forEach(function (place) {
        questionsOf(place).forEach(function (question) { if (found.indexOf(question) < 0) found.push(question) })
      })
      if (!found.length) return
      found.sort(function (a, b) { return a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1 })
      var anchor = found[0]
      if (!anchors.has(anchor)) anchors.set(anchor, [])
      anchors.get(anchor).push(claim)
      if (claim.basis === 'inferred' && !current.confirmed) {
        var row = found.length > 1 ? anchor.closest('.project-questionnaire-block') : null
        var marked = row && found.every(function (question) { return row.contains(question) }) ? row : anchor
        marked.classList.add('mardmo-review-inferred')
      }
    })
    anchors.forEach(function (claims, question) { drawSource(question, claims, current) })
  }

  function drawBar(page) {
    var anchor = document.querySelector(PAGE + ' > .sticky-top')
    var bar = element('div', 'mardmo-review-bar alert d-flex align-items-center gap-3 '
      + (page.confirmed ? 'alert-success' : 'alert-warning'))
    bar.setAttribute('role', 'status')
    bar.appendChild(element('i', 'bi ' + (page.confirmed ? 'bi-check2-circle' : 'bi-journal-text')))
    var message = element('div', 'flex-grow-1')
    var button = element('button', 'btn btn-sm flex-shrink-0 ' + (page.confirmed ? 'btn-outline-secondary' : 'btn-primary'))
    button.type = 'button'
    if (page.confirmed) {
      message.textContent = text('confirmed', { user: page.confirmed.user, date: when(page.confirmed.date) })
      button.textContent = text('undo')
      button.addEventListener('click', function () { button.disabled = true; send(page, 'undo') })
    } else {
      var stated = page.claims.filter(function (claim) { return claim.basis === 'stated' }).length
      message.textContent = text('pending', { stated: stated, inferred: page.claims.length - stated })
      button.textContent = text('confirm')
      button.addEventListener('click', function () { button.disabled = true; send(page, 'confirm') })
    }
    if (error) message.appendChild(element('div', 'text-danger', error))
    bar.appendChild(message)
    bar.appendChild(button)
    if (anchor) {
      anchor.insertAdjacentElement('afterend', bar)
    } else {
      var container = document.querySelector(PAGE)
      if (container) container.insertBefore(bar, container.firstChild)
    }
  }

  function drawSource(question, claims, page) {
    var head = question.querySelector('.project-questionnaire-question-text > .d-flex')
    var help = question.querySelector('[id^="question-help-"]')
    if (!head || !help) return
    var key = help.id
    // The badge says the basis: inferred if any claim of the question is, stated otherwise; grey once confirmed
    var basis = claims.some(function (claim) { return claim.basis === 'inferred' }) ? 'inferred' : 'stated'
    var button = element('button', 'mardmo-review-source mardmo-review-badge flex-shrink-0 text-nowrap '
      + 'mardmo-review-badge--' + (page.confirmed ? 'confirmed' : basis))
    button.type = 'button'
    button.title = text('source title')
    button.setAttribute('aria-expanded', open.has(key) ? 'true' : 'false')
    button.setAttribute('aria-label', text('source') + ': ' + text(basis))
    button.appendChild(element('i', 'bi bi-journal-text'))
    button.appendChild(element('span', 'mardmo-review-label', ' ' + text(basis + ' short')))
    var spacer = head.querySelector('.ms-auto')
    head.insertBefore(button, spacer ? spacer.nextSibling : null)

    var box = element('div', 'mardmo-review-box help-text mb-2')
    box.hidden = !open.has(key)
    claims.forEach(function (claim) { box.appendChild(describe(claim)) })
    var producer = page.producer || {}
    var by = [producer.name, producer.version].filter(Boolean).join(' ')
    if (by) {
      box.appendChild(element('div', 'mardmo-review-producer text-muted',
        text('producer', { producer: by, date: page.date ? when(page.date) : '' }).replace(/\s*\(\)\s*$/, '')))
    }
    question.querySelector('.project-questionnaire-question-text').insertAdjacentElement('afterend', box)
    button.addEventListener('click', function () {
      if (open.has(key)) open.delete(key); else open.add(key)
      box.hidden = !open.has(key)
      button.setAttribute('aria-expanded', open.has(key) ? 'true' : 'false')
    })
  }

  function describe(claim) {
    var entry = element('div', 'mardmo-review-claim mb-1')
    entry.appendChild(element('strong', '', text(claim.basis)))
    var evidence = claim.evidence || {}
    var where = []
    if (evidence.page !== undefined && evidence.page !== null) where.push(text('page', { page: evidence.page }))
    if (evidence.locator) where.push(evidence.locator)
    if (where.length) entry.appendChild(document.createTextNode(' (' + where.join(', ') + ')'))
    if (evidence.quote) entry.appendChild(element('blockquote', 'mardmo-review-quote mb-0', evidence.quote))
    if (claim.reason) entry.appendChild(element('div', 'mardmo-review-reason', text('reason', { reason: claim.reason })))
    return entry
  }

  function when(iso) {
    var date = new Date(iso)
    if (isNaN(date)) return iso
    return date.toLocaleString(document.documentElement.lang || undefined,
      { dateStyle: 'medium', timeStyle: 'short' })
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

  // MaRDMO's own elements: the review's, and the portal line's (curation.js), which draws next to it
  function ours(node) {
    return node.nodeType === 1 && node.className && typeof node.className === 'string'
      && (node.className.indexOf('mardmo-review') >= 0 || node.className.indexOf('mardmo-curation') >= 0)
  }

  new MutationObserver(function (mutations) {
    if (drawing) return
    var changed = mutations.some(function (mutation) {
      return Array.prototype.some.call(mutation.addedNodes, function (node) { return !ours(node) })
        || Array.prototype.some.call(mutation.removedNodes, function (node) { return !ours(node) })
    })
    if (changed) schedule()
  }).observe(document.documentElement, { childList: true, subtree: true })

  load()
})()
