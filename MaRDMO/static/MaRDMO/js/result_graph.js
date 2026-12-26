// The graph of the result page (export_result.html) and of the import's summary
// (import_summary.html): partials/_result_graph.html loads it after the graph's data
// (graph-data), its texts (graph-texts) and MARDI_URI.
function switchTab(tab) {
    var isList = tab === 'list';
    document.getElementById('view-list').hidden = !isList;
    document.getElementById('view-graph').hidden = isList;
    document.getElementById('tab-list-btn').classList.toggle('active', isList);
    document.getElementById('tab-graph-btn').classList.toggle('active', !isList);
    if (!isList && !window._cyInitialized) {
        window._cyInitialized = true;
        requestAnimationFrame(initGraph);
    }
}

// Texts of the graph in the language of the page (views.show_success)
var T = JSON.parse(document.getElementById('graph-texts').textContent);

var CLASS_COLORS = {
    'Mathematical Model':     '#4e79a7',
    'Research Problem':       '#f28e2b',
    'Formula':                '#e15759',
    'Computational Task':     '#76b7b2',
    'Quantity':               '#59a14f',
    'Algorithm':              '#edc948',
    'Algorithmic Task':       '#b07aa1',
    'Software':               '#ff9da7',
    'Benchmark':              '#9c755f',
    'Workflow':               '#bab0ac',
    'Process Step':           '#86bcb6',
    'Hardware':               '#d4a6c8',
    'CPU Model':              '#a0cbe8',
    'Dataset':                '#ffbe7d',
    'Experimental Method':    '#8cd17d',
    'Experimental Equipment': '#f1ce63',
    'Academic Discipline':    '#d37295',
    'Programming Language':   '#499894',
    'Publication':            '#e05c56',
    'Author':                 '#a0522d',
    'Journal':                '#6a8eb3'
};

async function initGraph() {
    var raw = JSON.parse(document.getElementById('graph-data').textContent);

    // Pre-render math literal nodes to PNG background images
    // Loaded by _mathjax_load.html, or before by another part of RDMO's page
    await (window.mardmoMathJaxReady ? window.mardmoMathJaxReady() : MathJax.startup.promise);
    await Promise.all(
        raw.nodes
            .filter(function(n) { return n.node_type === 'literal' && n.label.startsWith('\\('); })
            .map(async function(n) {
                var latex = n.label.slice(2, -2);
                try {
                    var wrapper = await MathJax.tex2svgPromise(latex, {display: false});
                    var svgEl = wrapper.querySelector('svg');
                    svgEl.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
                    if (!svgEl.hasAttribute('xmlns:xlink')) {
                        svgEl.setAttribute('xmlns:xlink', 'http://www.w3.org/1999/xlink');
                    }
                    svgEl.style.cssText = 'position:fixed;left:-9999px;top:-9999px;visibility:hidden;';
                    document.body.appendChild(svgEl);
                    var rect = svgEl.getBoundingClientRect();
                    var w = Math.ceil(rect.width)  || 60;
                    var h = Math.ceil(rect.height) || 30;
                    n.bg_w = w + 16;
                    n.bg_h = h + 12;
                    document.body.removeChild(svgEl);
                    svgEl.style.cssText = '';
                    // Render at 6× CSS pixels so Cytoscape can downsample without blurring
                    // at any zoom level. SVG background-image is blocked in canvas renderers,
                    // so we convert to PNG via an off-screen canvas.
                    var RS = 6;
                    svgEl.setAttribute('width',  (w * RS) + 'px');
                    svgEl.setAttribute('height', (h * RS) + 'px');
                    var svgUrl = 'data:image/svg+xml;base64,' + btoa(new XMLSerializer().serializeToString(svgEl));
                    n.bg_image = await new Promise(function(resolve) {
                        var img = new Image();
                        img.onload = function() {
                            var c = document.createElement('canvas');
                            c.width  = n.bg_w * RS;
                            c.height = n.bg_h * RS;
                            c.getContext('2d').drawImage(img,
                                Math.round((n.bg_w - w) / 2 * RS),
                                Math.round((n.bg_h - h) / 2 * RS),
                                w * RS, h * RS);
                            try { resolve(c.toDataURL('image/png')); } catch(e) { resolve(''); }
                        };
                        img.onerror = function() { resolve(''); };
                        img.src = svgUrl;
                    });
                } catch(e) { n.bg_image = ''; }
            })
    );

    var elements = raw.nodes.map(function(n) {
        var color, textColor;
        if (n.node_type === 'new') {
            color = CLASS_COLORS[n.cls] || '#888';
            textColor = '#fff';
        } else if (n.node_type === 'literal') {
            color = '#e8e8e8';
            textColor = '#555';
        } else {
            color = '#bbb';
            textColor = '#fff';
        }
        return { data: {
            id: n.id, label: n.bg_image ? '' : n.label,
            node_type: n.node_type, cls: n.cls,
            url: n.url, color: color, text_color: textColor,
            bg_image: n.bg_image || '', bg_w: n.bg_w || 0, bg_h: n.bg_h || 0,
            is_math: n.bg_image ? 1 : 0
        }};
    }).concat(raw.edges.map(function(e, i) {
        return { data: {
            id: 'e' + i, source: e.source, target: e.target,
            label: e.label, qualifiers: e.qualifiers
        }};
    }));

    var cy = cytoscape({
        container: document.getElementById('cy'),
        elements: elements,
        style: [
            {
                selector: 'node',
                style: {
                    'background-color':   'data(color)',
                    'border-width':       2,
                    'border-color':       '#fff',
                    'label':              'data(label)',
                    'color':              'data(text_color)',
                    'font-size':          10,
                    'text-valign':        'center',
                    'text-halign':        'center',
                    'text-wrap':          'wrap',
                    'text-max-width':     100,
                    'width':              'label',
                    'height':             'label',
                    'padding':            15,
                    'text-outline-color': 'data(color)',
                    'text-outline-width': 1.5,
                    'cursor':             'pointer'
                }
            },
            {
                selector: 'node[node_type = "item"]',
                style: {
                    'border-width': 3,
                    'border-color': '#999'
                }
            },
            {
                selector: 'node[node_type = "literal"]',
                style: {
                    'shape':              'rectangle',
                    'width':              'label',
                    'height':             'label',
                    'padding':            6,
                    'border-width':       2,
                    'border-color':       '#4a4a4a',
                    'text-outline-width': 0,
                    'font-size':          9
                }
            },
            {
                selector: 'node[is_math = 1]',
                style: {
                    'width':              'data(bg_w)',
                    'height':             'data(bg_h)',
                    'background-fit':     'contain',
                    'background-clip':    'node',
                    'background-color':   'white',
                    'label':              '',
                    'text-outline-width': 0,
                    'border-color':       '#4a4a4a',
                }
            },
            {
                selector: 'edge',
                style: {
                    'label':                     'data(label)',
                    'font-size':                 8,
                    'curve-style':               'bezier',
                    'target-arrow-shape':        'triangle',
                    'line-color':                '#ccc',
                    'target-arrow-color':        '#ccc',
                    'color':                     '#555',
                    'text-rotation':             'autorotate',
                    'text-background-color':     '#fff',
                    'text-background-opacity':   0.8,
                    'text-background-padding':   '2px',
                    'cursor':                    'pointer'
                }
            },
            {
                selector: ':selected',
                style: {
                    'border-width':        3,
                    'border-color':        '#333',
                    'line-color':          '#555',
                    'target-arrow-color':  '#555'
                }
            }
        ],
        layout: {
            name:          'cose',
            animate:       false,
            nodeRepulsion: 8000,
            idealEdgeLength: 120,
            gravity:       0.25,
            numIter:       1000
        }
    });
    // The graph, for the browser tests (tests/browser/test_progress.py)
    window.mardmoGraph = cy;

    // Defer resize/fit until after the browser has painted the container at its real size
    requestAnimationFrame(function() {
        requestAnimationFrame(function() {
            cy.resize();
            cy.fit(undefined, 30);
        });
    });

    // background-image data() mapper is unreliable for data URIs — set directly
    cy.nodes('[is_math = 1]').forEach(function(node) {
        node.style('background-image', node.data('bg_image'));
    });

    // Zoom buttons
    document.getElementById('btn-zoom-in').addEventListener('click', function() {
        cy.zoom({ level: cy.zoom() * 1.3, renderedPosition: { x: cy.width()/2, y: cy.height()/2 }});
    });
    document.getElementById('btn-zoom-out').addEventListener('click', function() {
        cy.zoom({ level: cy.zoom() / 1.3, renderedPosition: { x: cy.width()/2, y: cy.height()/2 }});
    });
    document.getElementById('btn-fit').addEventListener('click', function() {
        cy.fit(undefined, 30);
    });

    // Fullscreen toggle — elevate #view-graph to a fixed full-viewport overlay so
    // Cytoscape measures the correct width regardless of the surrounding page layout
    // (result.css: #view-graph.fullscreen)
    document.getElementById('btn-fullscreen').addEventListener('click', function() {
        var active = document.getElementById('view-graph').classList.toggle('fullscreen');
        this.innerHTML = active ? '&#x2715;' : '&#x2922;';
        this.title = active ? T.exit_fullscreen : T.fullscreen;
        requestAnimationFrame(function() {
            requestAnimationFrame(function() {
                cy.resize();
                cy.fit(undefined, 30);
            });
        });
    });

    // Node click → open portal link
    cy.on('tap', 'node', function(evt) {
        var url = evt.target.data('url');
        if (url) window.open(url, '_blank');
    });

    // Edge click → show qualifier tooltip.  Qualifier values can be
    // user text (parameters, comments), so the tooltip is built from
    // DOM nodes with textContent, never from an HTML string.
    var tooltip = document.getElementById('cy-tooltip');
    function _link(href, text) {
        var a = document.createElement('a');
        a.href = href;
        a.target = '_blank';
        a.rel = 'noopener';
        a.textContent = text;
        return a;
    }
    cy.on('tap', 'edge', function(evt) {
        var quals = evt.target.data('qualifiers') || [];
        if (!quals.length) { tooltip.hidden = true; return; }
        tooltip.replaceChildren();
        var heading = document.createElement('strong');
        heading.textContent = T.qualifiers;
        tooltip.append(heading, document.createElement('br'));
        quals.forEach(function(q) {
            var prop = document.createElement('em');
            prop.textContent = q.prop || '';
            var obj;
            if (q.obj_url) {
                obj = _link(q.obj_url, q.obj || '');
            } else if (q.obj_qid) {
                obj = _link(MARDI_URI + q.obj_qid, q.obj || '');
            } else {
                obj = document.createTextNode(q.obj || '');
            }
            tooltip.append(prop, ' → ', obj, document.createElement('br'));
        });
        tooltip.hidden = false;
        var e = evt.originalEvent;
        tooltip.style.left = (e.clientX + 14) + 'px';
        tooltip.style.top  = (e.clientY + 14) + 'px';
    });

    // Click on background → hide tooltip
    cy.on('tap', function(evt) {
        if (evt.target === cy) tooltip.hidden = true;
    });

    // ── Filter state ──────────────────────────────────────────────
    var hiddenClasses = new Set();
    var hideLiterals  = false;
    var hideExisting  = false;
    var hiddenProps   = new Set();

    function _applyFilters() {
        cy.elements().show();
        cy.nodes().filter(function(n) {
            return hideLiterals && n.data('node_type') === 'literal';
        }).hide();
        cy.nodes().filter(function(n) {
            return hideExisting && n.data('node_type') === 'item';
        }).hide();
        cy.nodes().filter(function(n) {
            return n.data('node_type') === 'new' && hiddenClasses.has(n.data('cls'));
        }).hide();
        cy.edges().filter(function(e) {
            return hiddenProps.has(e.data('label'));
        }).hide();
        cy.edges().filter(function(e) {
            return e.source().hidden() || e.target().hidden();
        }).hide();
        // After edge filtering, hide literal nodes with no visible connections
        cy.nodes('[node_type = "literal"]').filter(function(n) {
            return n.connectedEdges(':visible').length === 0;
        }).hide();
    }

    // ── Collect graph metadata for legend / filter panel ───────────
    var presentClasses = {};
    raw.nodes.forEach(function(n) {
        if (n.node_type === 'new' && n.cls) presentClasses[n.cls] = CLASS_COLORS[n.cls] || '#888';
    });
    var hasExisting = raw.nodes.some(function(n) { return n.node_type === 'item'; });
    var hasLiteral  = raw.nodes.some(function(n) { return n.node_type === 'literal'; });
    var allProps = [];
    var _propSeen = {};
    raw.edges.forEach(function(e) {
        if (e.label && !_propSeen[e.label]) { _propSeen[e.label] = true; allProps.push(e.label); }
    });
    allProps.sort();

    // ── Build legend HTML (entries are click-to-toggle) ────────────
    // Class and property names come from MaRDMO's configuration, but
    // are escaped anyway before going into the HTML string
    function _esc(text) {
        return String(text).replace(/[&<>"']/g, function(c) {
            return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
        });
    }
    // The look: result.css (.legend-*, .filter-*); only a class's colour is set here
    function _entry(attribute, swatch, label) {
        return '<span class="legend-entry" ' + attribute + ' title="' + _esc(T.toggle) + '">'
            + swatch + _esc(label) + '</span>';
    }
    var lh = '<div class="legend-entries">';
    Object.keys(presentClasses).forEach(function(cls) {
        lh += _entry('data-cls="' + _esc(cls) + '"',
            '<span class="legend-swatch" style="background:' + _esc(presentClasses[cls]) + '"></span>',
            T.new_class.replace('{class}', T.classes[cls] || cls));
    });
    if (hasExisting) {
        lh += _entry('data-type="existing"', '<span class="legend-swatch existing"></span>', T.existing_item);
    }
    if (hasLiteral) {
        lh += _entry('data-type="literal"', '<span class="legend-swatch literal"></span>', T.new_literal);
    }
    lh += '</div>';

    // ── Build filter panel HTML ────────────────────────────────────
    lh += '<div class="filter-toggle">'
        + '<button id="btn-filter-toggle">' + _esc(T.filters) + ' &#9660;</button></div>'
        + '<div id="cy-filter-panel" hidden>'
        + '<div class="filter-heading">' + _esc(T.node_types) + '</div>'
        + '<div class="filter-group">'
        + '<label><input type="checkbox" id="flt-literals" checked> ' + _esc(T.literal_values) + '</label>'
        + '<label><input type="checkbox" id="flt-existing" checked> ' + _esc(T.existing_items) + '</label>'
        + '</div>';
    if (allProps.length) {
        lh += '<div class="filter-heading">' + _esc(T.properties) + '</div>'
            + '<div class="filter-group">';
        allProps.forEach(function(p) {
            var pid = 'flt-p-' + p.replace(/[^a-zA-Z0-9]/g, '_');
            lh += '<label>'
                + '<input type="checkbox" class="flt-prop" data-prop="' + _esc(p) + '" id="' + pid + '" checked> '
                + _esc(p) + '</label>';
        });
        lh += '</div>';
    }
    lh += '</div>';

    var legendDiv = document.getElementById('cy-legend');
    legendDiv.innerHTML = lh;

    // ── Wire up legend click-toggles ───────────────────────────────
    function _setLegendActive(el, active) {
        el.classList.toggle('off', !active);
    }

    legendDiv.querySelectorAll('[data-cls]').forEach(function(el) {
        el.addEventListener('click', function() {
            var cls = el.getAttribute('data-cls');
            var nowHidden = !hiddenClasses.has(cls);
            if (nowHidden) hiddenClasses.add(cls); else hiddenClasses.delete(cls);
            _setLegendActive(el, !nowHidden);
            _applyFilters();
        });
    });

    var elLegendExisting = legendDiv.querySelector('[data-type="existing"]');
    var elLegendLiteral  = legendDiv.querySelector('[data-type="literal"]');
    var cbExisting = document.getElementById('flt-existing');
    var cbLiterals = document.getElementById('flt-literals');

    if (elLegendExisting) elLegendExisting.addEventListener('click', function() {
        hideExisting = !hideExisting;
        _setLegendActive(elLegendExisting, !hideExisting);
        cbExisting.checked = !hideExisting;
        _applyFilters();
    });
    if (elLegendLiteral) elLegendLiteral.addEventListener('click', function() {
        hideLiterals = !hideLiterals;
        _setLegendActive(elLegendLiteral, !hideLiterals);
        cbLiterals.checked = !hideLiterals;
        _applyFilters();
    });

    // ── Wire up filter panel ───────────────────────────────────────
    document.getElementById('btn-filter-toggle').addEventListener('click', function() {
        var panel = document.getElementById('cy-filter-panel');
        var open  = !panel.hidden;
        panel.hidden = open;
        this.innerHTML = _esc(T.filters) + ' ' + (open ? '&#9660;' : '&#9650;');
    });

    cbLiterals.addEventListener('change', function() {
        hideLiterals = !this.checked;
        if (elLegendLiteral) _setLegendActive(elLegendLiteral, !hideLiterals);
        _applyFilters();
    });
    cbExisting.addEventListener('change', function() {
        hideExisting = !this.checked;
        if (elLegendExisting) _setLegendActive(elLegendExisting, !hideExisting);
        _applyFilters();
    });

    legendDiv.querySelectorAll('.flt-prop').forEach(function(cb) {
        cb.addEventListener('change', function() {
            var prop = cb.getAttribute('data-prop');
            if (cb.checked) hiddenProps.delete(prop); else hiddenProps.add(prop);
            _applyFilters();
        });
    });
}
