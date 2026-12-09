/* MaRDMO: a spinner while MaRDMO fills the documentation from the MaRDI Portal or Wikidata.

When an item of the MaRDI Portal or Wikidata is selected in a dropdown of RDMO's interview, MaRDMO
fills its page and the pages of the items it leads to in the request that saves the answer; RDMO
then loads the values of the page again.  That can take seconds, and RDMO's own sign of it is small.
This script watches RDMO's requests (window.fetch): a save of an answer whose external_id is a
mardi: or wikidata: ID that takes longer than DELAY shows a blocking overlay with a spinner in the
MaRDI colours, until the answer to the save and the following reload of the page's values are
there (at most AFTER after the save, if RDMO loads nothing).  Answers changed meanwhile could be
overwritten by the reload, hence blocking.  Every other request passes as it is; if RDMO stops
using fetch, there is no overlay and nothing else changes.
*/
(function () {
  'use strict'

  var script = document.currentScript
  var DELAY = 400 // ms a save must take before the overlay shows
  var AFTER = 2000 // ms to wait for RDMO's reload of the page's values after a save
  var ID = 'mardmo-fill'
  var BLUE = '#005EAD' // MaRDI blue
  var ORANGE = '#EB6621' // MaRDI orange
  // A save of one answer (POST of a new one, PUT of one), not of a set or a file
  var SAVE = /\/api\/v1\/projects\/projects\/\d+\/values\/(\d+\/)?$/
  // RDMO's reload of the page's values
  var RELOAD = /\/api\/v1\/projects\/projects\/\d+\/values\/$/

  var fills = 0 // saves that fill, not finished yet
  var waiting = [] // fills whose save is answered, waiting for the reload
  var showTimer = null
  var overlay = null

  function text(source) {
    var name = source === 'wikidata' ? 'textWikidata' : 'textMardi'
    return (script && script.dataset[name]) ||
      'MaRDMO is filling in the documentation from ' + (source === 'wikidata' ? 'Wikidata' : 'the MaRDI Portal') + '…'
  }

  function spinner() {
    var svg = 'http://www.w3.org/2000/svg'
    var element = document.createElementNS(svg, 'svg')
    element.setAttribute('class', ID + '-spinner')
    element.setAttribute('viewBox', '0 0 50 50')
    element.setAttribute('aria-hidden', 'true')
    ;[['outer', 20, BLUE], ['inner', 13, ORANGE]].forEach(function (ring) {
      var group = document.createElementNS(svg, 'g')
      group.setAttribute('class', ID + '-' + ring[0])
      var circle = document.createElementNS(svg, 'circle')
      circle.setAttribute('cx', '25')
      circle.setAttribute('cy', '25')
      circle.setAttribute('r', String(ring[1]))
      circle.setAttribute('fill', 'none')
      circle.setAttribute('stroke', ring[2])
      circle.setAttribute('stroke-width', '4')
      circle.setAttribute('stroke-linecap', 'round')
      group.appendChild(circle)
      element.appendChild(group)
    })
    return element
  }

  function show(source) {
    if (!overlay) {
      overlay = document.createElement('div')
      overlay.className = ID
      overlay.setAttribute('role', 'status')
      overlay.setAttribute('aria-live', 'polite')
      var box = document.createElement('div')
      box.className = ID + '-box'
      box.appendChild(spinner())
      var message = document.createElement('span')
      message.className = ID + '-text'
      box.appendChild(message)
      overlay.appendChild(box)
      document.body.appendChild(overlay)
    }
    overlay.querySelector('.' + ID + '-text').textContent = text(source)
  }

  function start(source) {
    fills += 1
    if (!showTimer && !overlay) {
      showTimer = setTimeout(function () {
        showTimer = null
        if (fills > 0) show(source)
      }, DELAY)
    }
  }

  function finish() {
    fills = Math.max(0, fills - 1)
    if (fills > 0) return
    clearTimeout(showTimer)
    showTimer = null
    if (overlay) {
      overlay.remove()
      overlay = null
    }
  }

  // The save is answered: wait for RDMO's reload of the page's values, at most AFTER
  function awaitReload() {
    var entry = { timer: null }
    entry.timer = setTimeout(function () {
      waiting.splice(waiting.indexOf(entry), 1)
      finish()
    }, AFTER)
    waiting.push(entry)
  }

  // {kind: 'fill', source} for a save that fills, {kind: 'reload'} for RDMO's reload, or null
  function classify(input, init) {
    try {
      var method = ((init && init.method) || (input && input.method) || 'GET').toUpperCase()
      var path = new URL(typeof input === 'string' ? input : input.url, window.location.href).pathname
      if ((method === 'POST' || method === 'PUT') && SAVE.test(path) && init && typeof init.body === 'string') {
        var id = (JSON.parse(init.body) || {}).external_id || ''
        if (/^mardi:/.test(id)) return { kind: 'fill', source: 'mardi' }
        if (/^wikidata:/.test(id)) return { kind: 'fill', source: 'wikidata' }
      } else if (method === 'GET' && waiting.length && RELOAD.test(path)) {
        return { kind: 'reload' }
      }
    } catch (error) {
      // Not a request this script can read: it passes as it is
    }
    return null
  }

  var realFetch = window.fetch
  if (typeof realFetch !== 'function') return

  window.fetch = function (input, init) {
    var request = classify(input, init)
    var promise = realFetch.apply(this, arguments)
    if (!request) return promise
    if (request.kind === 'fill') {
      start(request.source)
      promise.then(function (response) {
        if (response && response.ok) awaitReload()
        else finish()
      }, finish)
    } else {
      // The reload a finished save waits for: the overlay goes when it is answered
      var entry = waiting.shift()
      clearTimeout(entry.timer)
      promise.then(finish, finish)
    }
    return promise
  }
})()
