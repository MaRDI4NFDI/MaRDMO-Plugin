/* MaRDMO: the LaTeX of the formula and symbol questions, rendered below their fields in RDMO's questionnaire.

The questionnaire marks these questions by an empty <span class="mardmo-math"> in their help text
(RDMO shows a question's help as HTML).  For each value of a marked question, the TeX typed is
rendered by MaRDMO's MathJax (SVG) below its field while typing (#190).  The field is only read.

After a pause in typing, MaRDMO's tex_check view gives the MaRDI Portal's verdict (the checks and the
export use the same, with the same cache):
- invalid: its message below the rendering;
- valid, but MathJax cannot render the formula as typed (shorthands of the portal's checker such
  as \R): the checker's form is rendered instead;
- no verdict (the portal is not reachable): nothing for the user (data-check="unverified").
Errors (the portal's, or MathJax's where the portal has none) appear only when the user stops
typing or leaves the field; meanwhile the last formula that could be rendered stays, dimmed, so a
half-typed \begin{align} does not flash an error.

MathJax is loaded only on a page with a marked question.  The questionnaire is drawn by React, which
redraws its fields and changes pages without loading the page (RDMO 3, #406); a MutationObserver puts
the rendering back where it is gone.  The fields of RDMO's dialogs inside a question (reuse an answer)
are not the question's: they are left alone.
*/
(function () {
  'use strict'

  var script = document.currentScript
  var MARKER = '.mardmo-math'
  var QUESTION = '.project-questionnaire-question' // RDMO 3's question
  var FIELD = '.project-questionnaire-input' // its field and buttons, one per value
  var PREVIEW = 'mardmo-math-preview'
  var RENDER_WAIT = 300 // ms after the last key: render
  var CHECK_WAIT = 1000 // ms after the last key: ask the portal
  var SETTLE_WAIT = 1800 // ms after the last key: show errors
  var mathjax = null
  var verdicts = new Map() // TeX -> the portal's verdict, for this page
  var states = new WeakMap() // rendering element -> its state
  var timers = new WeakMap() // input -> its timers

  function text(name, fallback) {
    return (script && script.dataset['text' + name]) || fallback
  }

  // MathJax's startup promise once it is loaded (by this script or by the export preview or import summary,
  // which RDMO 3 shows on the same page: _mathjax_load.html)
  function loaded() {
    return new Promise(function (resolve, reject) {
      (function wait() {
        var startup = window.MathJax && window.MathJax.startup
        if (startup && startup.promise && startup.document) startup.promise.then(resolve, reject)
        else setTimeout(wait, 50)
      })()
    })
  }

  // MathJax, loaded once on demand (unless the page has it already); the safe configuration
  // (_mathjax_safe_config.html) is merged.  The page is not typeset: the export preview and the import
  // summary typeset their HTML themselves.
  function loadMathJax() {
    if (!mathjax) {
      if (document.getElementById('MathJax-script')) {
        mathjax = loaded()
      } else {
        window.MathJax = window.MathJax || {}
        window.MathJax.startup = Object.assign(window.MathJax.startup || {}, { typeset: false })
        window.MathJax.svg = Object.assign({ fontCache: 'none' }, window.MathJax.svg || {})
        var tag = document.createElement('script')
        tag.id = 'MathJax-script'
        tag.src = script.dataset.mathjax
        tag.async = true
        mathjax = new Promise(function (resolve, reject) {
          tag.onerror = reject
          loaded().then(resolve, reject)
        })
        document.head.appendChild(tag)
      }
    }
    return mathjax
  }

  // MathJax's explanation why it cannot render tex, or null: an error, or an unknown command (which
  // MathJax shows in red; here it is an error, so a typo such as \fracc gets a message and a shorthand
  // only the portal knows (\R) its checker's form)
  function problem(tex) {
    return window.MathJax.tex2mmlPromise(tex).then(function (mml) {
      var doc = new DOMParser().parseFromString(mml, 'text/xml')
      var error = doc.querySelector('merror')
      if (error) return error.getAttribute('data-mjx-error') || error.textContent.trim()
      var unknown = Array.from(doc.querySelectorAll('mtext[mathcolor="red"]')).find(function (node) {
        return node.textContent.trim().charAt(0) === '\\'
      })
      return unknown ? 'Undefined control sequence ' + unknown.textContent.trim() : null
    }, function (err) {
      return err.message
    })
  }

  function marked(element) {
    if (!element.closest || element.closest('.modal')) return null
    var question = element.closest(QUESTION)
    return question && question.querySelector(MARKER) ? question : null
  }

  // The inputs of the marked questions (one per value)
  function inputs() {
    var found = []
    document.querySelectorAll(QUESTION).forEach(function (question) {
      if (!question.querySelector(MARKER)) return
      question.querySelectorAll(FIELD + ' input[type="text"], ' + FIELD + ' textarea').forEach(function (input) {
        if (!input.closest('.modal')) found.push(input)
      })
    })
    return found
  }

  function previewOf(input) {
    var container = input.closest(FIELD)
    if (!container) return null
    var preview = container.querySelector(':scope > .' + PREVIEW)
    if (!preview) {
      preview = document.createElement('div')
      preview.className = PREVIEW
      preview.setAttribute('aria-live', 'polite')
      container.appendChild(preview)
    }
    return preview
  }

  function stateOf(preview) {
    var state = states.get(preview)
    if (!state) {
      // tex: what is rendered; node: its rendering (null if MathJax cannot); good: the last rendering;
      // error: MathJax's message; verdict: the portal's; settled: the user stopped typing
      state = { tex: null, node: null, good: null, error: null, verdict: null, settled: true }
      states.set(preview, state)
    }
    return state
  }

  function hint(prefix, message) {
    var element = document.createElement('span')
    element.className = PREVIEW + '-hint'
    element.textContent = prefix + ' ' + message
    return element
  }

  function draw(preview, state) {
    var children = []
    var verdict = state.verdict
    if (state.node) {
      children.push(state.node)
    } else if (!state.settled && state.good) {
      // Still typing: the last formula that could be rendered, dimmed
      var stale = document.createElement('div')
      stale.className = PREVIEW + '-stale'
      stale.appendChild(state.good)
      children.push(stale)
    }
    if (state.settled) {
      if (verdict && verdict.state === 'invalid') {
        children.push(hint(text('Portal', 'The MaRDI Portal does not accept this formula:'), verdict.message))
      } else if (state.error && !(verdict && verdict.state === 'valid')) {
        children.push(hint(text('Error', 'MathJax cannot show this formula:'), state.error))
      }
    }
    preview.dataset.check = verdict ? verdict.state : ''
    preview.replaceChildren.apply(preview, children)
    if (window.MathJax && window.MathJax.startup && window.MathJax.startup.document) {
      window.MathJax.startup.document.clear()
      window.MathJax.startup.document.updateDocument()
    }
  }

  // MathJax's rendering of tex: {node} or {error}
  function typeset(tex) {
    return loadMathJax().then(function () {
      return problem(tex)
    }).then(function (error) {
      if (error) return { error: error }
      return window.MathJax.tex2svgPromise(tex, { display: true }).then(function (node) {
        return { node: node }
      })
    })
  }

  function render(input) {
    var preview = previewOf(input)
    if (!preview) return Promise.resolve()
    var state = stateOf(preview)
    var tex = input.value.trim()
    if (state.tex === tex) return Promise.resolve()
    state.tex = tex
    state.verdict = verdicts.get(tex) || null
    if (!tex) {
      state.node = state.good = state.error = null
      draw(preview, state)
      return Promise.resolve()
    }
    return typeset(tex).then(function (result) {
      if (state.tex !== tex) return // typed on meanwhile
      state.node = result.node || null
      state.error = result.error || null
      if (state.node) state.good = state.node
      return useChecked(preview, state, tex)
    }).then(function () {
      if (state.tex === tex) draw(preview, state)
    }).catch(function () {
      preview.replaceChildren() // MathJax not available: no rendering
    })
  }

  // The portal accepts what MathJax cannot render as typed: its checker's form is rendered
  function useChecked(preview, state, tex) {
    var verdict = state.verdict
    if (state.node || !verdict || verdict.state !== 'valid' || !verdict.checked) return Promise.resolve()
    return typeset(verdict.checked).then(function (result) {
      if (state.tex !== tex || !result.node) return
      state.node = state.good = result.node
      state.error = null
    })
  }

  function check(input) {
    var preview = previewOf(input)
    var url = script.dataset.texCheck
    var tex = input.value.trim()
    if (!preview || !url || !tex) return
    var state = stateOf(preview)
    var known = verdicts.get(tex)
    var asked = known ? Promise.resolve(known) : fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'X-CSRFToken': script.dataset.csrf || '' },
      body: 'tex=' + encodeURIComponent(tex)
    }).then(function (response) {
      return response.ok ? response.json() : { state: 'unverified', message: '', checked: '' }
    }).catch(function () {
      return { state: 'unverified', message: '', checked: '' }
    }).then(function (verdict) {
      if (verdict.state !== 'unverified') verdicts.set(tex, verdict) // no verdict: asked again later
      return verdict
    })
    asked.then(function (verdict) {
      if (state.tex !== tex) return
      state.verdict = verdict
      return useChecked(preview, state, tex).then(function () {
        if (state.tex === tex) draw(preview, state)
      })
    })
  }

  function settle(input) {
    var preview = previewOf(input)
    if (!preview) return
    var state = stateOf(preview)
    state.settled = true
    draw(preview, state)
  }

  function timersOf(input) {
    var own = timers.get(input)
    if (!own) {
      own = {}
      timers.set(input, own)
    }
    return own
  }

  function stop(input) {
    var own = timersOf(input)
    clearTimeout(own.render)
    clearTimeout(own.check)
    clearTimeout(own.settle)
  }

  // Typing: render soon, ask the portal after a pause, show errors after a longer one
  document.addEventListener('input', function (event) {
    var input = event.target
    if (!marked(input)) return
    var preview = previewOf(input)
    if (!preview) return
    stateOf(preview).settled = false
    stop(input)
    var own = timersOf(input)
    own.render = setTimeout(function () { render(input) }, RENDER_WAIT)
    own.check = setTimeout(function () { render(input).then(function () { check(input) }) }, CHECK_WAIT)
    own.settle = setTimeout(function () { settle(input) }, SETTLE_WAIT)
  })

  // Leaving the field: everything at once
  document.addEventListener('focusout', function (event) {
    var input = event.target
    if (!marked(input)) return
    stop(input)
    render(input).then(function () {
      check(input)
      settle(input)
    })
  })

  // A field without its rendering (on loading, a new tab, page or value, after React redrew it)
  function scan() {
    var found = inputs()
    found.forEach(function (input) {
      var preview = previewOf(input)
      if (!preview) return
      var state = stateOf(preview)
      // A field being typed into is the input handler's (pauses before asking the portal)
      if (!state.settled || state.tex === input.value.trim()) return
      render(input).then(function () { check(input) })
    })
  }

  var pending = false
  new MutationObserver(function () {
    if (pending) return
    pending = true
    window.requestAnimationFrame(function () {
      pending = false
      scan()
    })
  }).observe(document.body, { childList: true, subtree: true })
  scan()
})()
