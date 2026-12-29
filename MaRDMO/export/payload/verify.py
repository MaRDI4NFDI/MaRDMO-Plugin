'''The finished payload against the portal's rules and the portal itself.

:class:`VerifyMixin` is a part of :class:`~MaRDMO.export.payload.GeneratePayload`:
it marks statements and aliases the portal has already, merges qualifiers
into portal statements, compares symbols and rejects values the portal
would not take.
'''

from ...sources.http import check_deadline
from . import claims
from .errors import DocumentationProblem
from .validation import dangling_references, invalid_values, tagged_texts


class VerifyMixin:
    '''Checks of the payload before anything is posted.'''

    def final_checks(self, api_url):
        '''Check the finished payload against the portal's rules and the portal itself.

        Runs :meth:`check_existing_relations`, :meth:`check_existing_aliases` and :meth:`validate_identifiers`
        and reports the problems of both at once (#152), so the preview lists
        all of them, not only those of the first check.  The existence check
        comes first: values of statements that are on the portal already are
        not written, so they are not validated (#167).

        Raises:
            DocumentationProblem: Every invalid value and every symbol that
                stands for another quantity on the portal, one argument each.
            PortalUnavailable: If the portal does not answer.
            ValueError: A placeholder without item (an internal error).
        '''
        problems = []
        try:
            self.check_existing_relations(api_url)
        except DocumentationProblem as problem:
            problems += problem.args
        self.check_existing_aliases(api_url)
        try:
            self.validate_identifiers()
        except DocumentationProblem as problem:
            problems += problem.args
        if problems:
            raise DocumentationProblem(*problems)

    def validate_identifiers(self):
        '''Reject malformed URLs, DOIs, swMATH IDs, dates and amounts before anything is posted.

        Applies the strict rules from :mod:`~MaRDMO.components.validators` to every URL
        statement and qualifier and to every "DOI" and "swMath work ID" value,
        checks that every time value is a ``+YYYY-MM-DDThh:mm:ssZ`` string and
        every quantity amount a Wikibase decimal (``+8``, ``+1.5``).
        This catches values that bypassed the pre-save validator, the preview
        and the checks, so an export never fails halfway because of them.
        Only what is written: statements the portal has already
        (:meth:`check_existing_relations` marked them) are left out (#167);
        see :func:`~MaRDMO.export.payload.validation.invalid_values`.

        Raises:
            DocumentationProblem: One argument per invalid value, naming item and property.
            ValueError: One argument per placeholder without item, or per new item whose label or
                description ends with a source tag (internal errors; :func:`~MaRDMO.export.payload.validation.tagged_texts`).
        '''
        errors = invalid_values(self.state.dictionary, self.wikibase['properties'])
        if errors:
            raise DocumentationProblem(*errors)
        dangling = dangling_references(self.state.dictionary) + tagged_texts(self.state.dictionary)
        if dangling:
            # an internal error, not the user's: a plain ValueError
            raise ValueError(*dangling)

    def check_existing_relations(self, api_url):
        '''Mark every RELATION entry that already exists on the portal.

        Fetches the claims of the existing items the RELATION entries belong
        to (wbgetentities, 50 items per request) and decides each entry with
        :func:`~MaRDMO.export.payload.claims.exists_in_claims`.  The qualifier merge
        and the symbol check use the same claims.  Failed requests are retried after
        :data:`~MaRDMO.sources.http.EXPORT_RETRY_WAITS`; all of them together give
        up after :data:`~MaRDMO.sources.http.EXPORT_CHECK_DEADLINE` seconds (in the
        preview its shorter limits, :func:`~MaRDMO.sources.http.check_limits`).

        Args:
            api_url: Action API URL of the portal.

        Raises:
            PortalUnavailable: If the claims cannot be fetched.  Posting without
                the check would duplicate statements on existing items.
        '''
        relations = {key: entry for key, entry in self.state.dictionary.items() if key.startswith('RELATION')}
        if not relations:
            return

        deadline = check_deadline()
        subjects = {claims.resolve_item_reference(self.state.dictionary, entry['url'].split('/')[-2])
                    for entry in relations.values()}
        found = self._fetch_claims(
            sorted(s for s in subjects if isinstance(s, str) and claims.QID_RE.match(s)), api_url, deadline,
            'statements',
        )
        for entry in relations.values():
            entry['exists'] = claims.exists_in_claims(self.state.dictionary, entry, found)

        # Statements that only add qualifiers (e.g. another assumption) extend
        # the portal statement instead of duplicating it
        self.merge_qualifiers(api_url, deadline)
        # Symbols of formulas: complete a symbol without quantity, stop if it
        # stands for another quantity
        self.check_symbols(api_url, deadline)
        # The number of cores of a CPU: one, not another one than the portal's
        claims.check_shared_values(self.state.dictionary, self.wikibase['properties'],
                                   lambda qids: self._fetch_claims(qids, api_url, deadline, 'statements'))

    def check_existing_aliases(self, api_url):
        '''Mark every ALIAS entry whose alias the portal item has already (``exists``).

        Aliases of existing items are posted one by one; one the item has is
        not posted again, as a statement on the portal is not.  One request
        per 50 items, only with ALIAS entries.

        Raises:
            PortalUnavailable: If the aliases cannot be fetched.
        '''
        aliases = {key: entry for key, entry in self.state.dictionary.items() if key.startswith('ALIAS')}
        if not aliases:
            return
        subjects = {claims.resolve_item_reference(self.state.dictionary, entry['url'].split('/')[-3])
                    for entry in aliases.values()}
        found = claims.fetch_aliases(sorted(s for s in subjects if isinstance(s, str) and claims.QID_RE.match(s)),
                                     api_url, check_deadline())
        for entry in aliases.values():
            entry['exists'] = claims.alias_exists(self.state.dictionary, entry, found)

    def _fetch_claims(self, qids, api_url, deadline, what):
        '''Return ``{qid: claims}`` of portal items (:func:`~MaRDMO.export.payload.claims.fetch_claims`).

        Items fetched before during this export are taken from the earlier
        answer (the existence check, the qualifier merge and the symbol check need the same).
        '''
        return claims.fetch_claims(qids, api_url, deadline, what, claims.shared_claims(self._claims))

    def merge_qualifiers(self, api_url, deadline=None):
        '''Turn new statements that only add qualifiers into additions to the portal statement.

        See :func:`~MaRDMO.export.payload.claims.merge_qualifiers`.
        '''
        claims.merge_qualifiers(self.state.dictionary, self.wikibase['properties'],
                                lambda qids: self._fetch_claims(qids, api_url, deadline, 'statements'))

    def check_symbols(self, api_url, deadline=None):
        '''Compare new "in defining formula" statements with the symbols of the item on the portal.

        See :func:`~MaRDMO.export.payload.claims.check_symbols`.
        '''
        claims.check_symbols(self.state.dictionary, self.wikibase['properties'],
                             lambda qids: self._fetch_claims(qids, api_url, deadline, 'formulas'))
