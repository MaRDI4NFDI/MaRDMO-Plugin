<?php
// A local MaRDI Wikibase for MaRDMO's end-to-end tests (#242); never for production.
// Loaded last (after zzz_deployment_env.php, which loads prod/WikibaseConfig.php).

// The statements the search indexes (haswbstatement), by the local IDs of MaRDMO's
// vocabulary (tools/local_wikibase/bootstrap.py writes the file; production IDs before)
$mardmoE2eProperties = '/var/mardmo-e2e/search_properties.json';
if ( is_readable( $mardmoE2eProperties ) ) {
	$wgWBRepoSettings['searchIndexProperties'] = json_decode( file_get_contents( $mardmoE2eProperties ), true );
}

// A new search index with MaRDI's settings needs more than the 5000 fields of Wikibase.php
// ("Limit of total fields [5000] has been exceeded"). Set after all settings and extensions:
// set here only, the limit stayed 5000
$wgExtensionFunctions[] = static function () {
	global $wgCirrusSearchExtraIndexSettings;
	$wgCirrusSearchExtraIndexSettings['index.mapping.total_fields.limit'] = 20000;
};

// Constraint checks ask the local query service, not the production one
$wgWBQualityConstraintsSparqlEndpoint = 'http://wdqs:9999/bigdata/namespace/wdq/sparql';

// Jobs in the database, run by runJobs.php: production sends them to EventGate, which the
// dev setup has not, and its job runner image is not public
$wgJobTypeConf['default'] = [ 'class' => 'JobQueueDB', 'order' => 'random', 'claimTTL' => 3600 ];
