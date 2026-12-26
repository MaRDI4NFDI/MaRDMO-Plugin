/* MaRDMO: the layout of a filled dropdown in RDMO's questionnaire, as the open dropdown shows its options (#226).

The open dropdown shows an option of MaRDMO with a badge of its source, its label in bold and its
description in grey (the option's help, #142).  RDMO shows a filled dropdown by the stored text only,
"Label (Description) [source]", which ends with the item's source (MaRDMO.core.ids.item_text).  This
script draws the same layout next to that text, badge and label on the first line and the description
on the second, each line cut with "…" where it is too long, and hides the text visually; screen readers
still read it, the layout is aria-hidden.  The stored answer is never touched.

Only texts that end with a source tag ([mardi], [wikidata], [project]) are laid out: answers saved
before the tag, and the fields of other plugins, stay as they are.  The text is read as
MaRDMO.core.values.extract_parts reads it: the tag from the end, then the description from the end of
the rest (the closing bracket and the one that opens it, after a space); "No Description Provided!" is
not shown.  The questionnaire is drawn by React, which redraws its fields; a MutationObserver puts the
layout back where it is gone.
*/
(function () {
  'use strict'

  var script = document.currentScript
  var TAG = / \[(mardi|wikidata|project)\]$/
  var LAYOUT = 'mardmo-selected'
  var HIDDEN = 'mardmo-selected-text'
  var NO_DESCRIPTION = 'No Description Provided!'
  var badges = {}
  try {
    badges = JSON.parse((script && script.dataset.badges) || '{}')
  } catch (error) {
    badges = {}
  }

  // [label, description] of "Label (Description)", read from the end (as _split_description)
  function split(text) {
    if (text.slice(-1) !== ')') return [text, '']
    var depth = 0
    for (var index = text.length - 1; index >= 0; index--) {
      var char = text[index]
      if (char === ')') {
        depth += 1
      } else if (char === '(') {
        depth -= 1
        if (depth === 0) {
          if (index > 0 && text[index - 1] === ' ' && text.slice(0, index - 1).trim()) {
            return [text.slice(0, index - 1).replace(/\s+$/, ''), text.slice(index + 1, -1).trim()]
          }
          return [text, '']
        }
      }
    }
    return [text, '']
  }

  // {source, label, description} of a stored text, or null without a source tag
  function parts(text) {
    var found = TAG.exec(text)
    if (!found) return null
    var rest = split(text.slice(0, found.index).replace(/\s+$/, ''))
    return { source: found[1], label: rest[0], description: rest[1] === NO_DESCRIPTION ? '' : rest[1] }
  }

  function span(text, name, style) {
    var element = document.createElement('span')
    element.textContent = text
    element.className = LAYOUT + '-' + name
    if (style) element.setAttribute('style', style)
    return element
  }

  // A line of the layout: as wide as the field, cut with "…" where it is too long
  function line() {
    var element = document.createElement('span')
    element.className = LAYOUT + '-line'
    return element
  }

  // As the open dropdown shows the option (#142): badge and label on the first line, the description below
  function layout(item) {
    var element = document.createElement('span')
    element.className = LAYOUT
    element.setAttribute('aria-hidden', 'true')
    element.dataset.source = item.source
    var colours = badges[item.source] || ['#eee', '#333']
    var first = line()
    // The look: css/interview.css; the badge's colours are those of the open dropdown
    first.appendChild(span(item.source, 'badge', 'background:' + colours[0] + ';color:' + colours[1]))
    first.appendChild(span(item.label, 'label'))
    element.appendChild(first)
    if (item.description) {
      var second = line()
      second.appendChild(span(item.description, 'description'))
      element.appendChild(second)
    }
    return element
  }

  // The stored text of a filled dropdown: the first span of RDMO's option (OptionText)
  function textOf(value) {
    var option = value.querySelector('.project-questionnaire-select-option')
    return option && option.firstElementChild
  }

  function apply(value) {
    var text = textOf(value)
    if (!text) return
    var shown = (text.textContent || '').trim()
    var existing = value.querySelector('.' + LAYOUT)
    if (existing && existing.dataset.text === shown && text.classList.contains(HIDDEN)) return
    if (existing) existing.remove()
    var item = parts(shown)
    if (!item) {
      text.classList.remove(HIDDEN)
      return
    }
    var element = layout(item)
    element.dataset.text = shown
    text.classList.add(HIDDEN)
    text.parentNode.insertBefore(element, text.nextSibling)
  }

  function scan() {
    document.querySelectorAll('.react-select__single-value').forEach(apply)
  }

  var pending = false
  new MutationObserver(function () {
    if (pending) return
    pending = true
    window.requestAnimationFrame(function () {
      pending = false
      scan()
    })
  }).observe(document.body, { childList: true, subtree: true, characterData: true })
  scan()
})()
