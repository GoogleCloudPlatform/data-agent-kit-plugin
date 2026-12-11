# Changelog

## [1.4.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/1.4.0...1.4.0) (2026-12-11)


### Features

* Add AI.AGG function to Data Agent Kit ([9431ff2](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/9431ff2d66468dcbe578499367699eba6cf03af3))
* add Bigtable basics skill and EvalBench test cases to DAK ([e06c822](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e06c822566e46f0d3ccebc969550dd75cc24f944))
* Add codex-install.ps1 script for Windows installation ([#33](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/33)) ([85de74d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/85de74d9d7f70b82964fbab88f58961d8e788b09))
* Add create_notebook and get_cell_outputs tools ([#27](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/27)) ([06d5e67](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/06d5e679479cd604a2cc98c1878064a55df9e24a))
* add DAK setup script ([6003384](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6003384158243bba4f24f6c977216a75bab19e09))
* Add data validation pre/post upgrade based on synthetic data ([d91a395](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d91a3954ad70da986a17da680dd53b443538432a))
* Add event-log-driven synthetic data generation to Managed Spark upgrades. ([95c5571](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/95c55718a82ca0f01efc9a53aaedc27134439e02))
* Add Managed Spark 4.0 support to upgrade. ([b3dcbc0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b3dcbc029c187e4cfe95f52a4a04e2f4be137a61))
* add notebook MCP configuration for Gemini, Codex, and Claude plugins ([#19](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/19)) ([c3f2d4d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c3f2d4d3d2cea1b3563f6dcc99e84e46e8456da8))
* Add onboarding support for Codex and Agy CLI. ([36720b7](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/36720b7a35c2f894be53a8fb4a80cc2f9b629b3c))
* Add resolving-mcp-region-configs skill to Data Agent Common ([0878ed8](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/0878ed83ce665501651c0fd1e5283b135c3e4dd2))
* Add semantic schema mapping skill for ontology driven data engineering ([f015039](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f01503992d4308bcc90792b7aa2ae35a1653f3ee))
* Add semantic-ontology skill for OSI+G semantic model discovery ([79164ae](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/79164aefac0d710d2c20ebe605115b2e66a7c18f))
* Add Spark 4.0 BigQuery connector coordinates to gcp-spark skill ([e86233d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e86233ddaeee10a10ffcdc564bc792a46cd85944))
* Add Spark Connect session lifecycle guide with DataprocSparkSession to gcp_spark skill ([b977284](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b97728471647bc2eaf38ce49022c8414caa5de5a))
* Add Standalone Notebook MCP Server ([#4](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/4)) ([0ec4307](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/0ec4307d541195c10972ebec32de7764617d6bd3))
* Avoid redundant cluster creation for serverless batch jobs in gcp_spark skill ([15d9e27](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/15d9e272522613e49a6b0853b5d677ae4d287376))
* Bigtable MCP support ([26f175e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/26f175e8e3f29a5e4103a05a102a522a5dcd7861)), refs [#146](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/146)
* Bigtable MCP support ([c58f5e9](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c58f5e9d98d9cf94052d049712af8d27e03be5c8)), refs [#146](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/146)
* bootstrap repository with data-cloud-ai-dev-kit structure and skills ([#1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/1)) ([6958559](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/695855962702b2e33677f830dc1820b046f55071))
* Bundle IDE Proxy and Implement Resilience Fallback ([#16](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/16)) ([6b160e5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6b160e58cf16a7cf870436d88dafa9839509b2b0))
* Cleanup Claude and Codex plugin configs. ([d5357d1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d5357d1016a7a5ccdb0df2920e0e507faf9e8d5b))
* **dak-setup:** add DAK plugin setup skill and CLI bundle ([ca53915](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ca53915c64b8eb2c7b6bd4fb336987ca421c5a2e))
* **dak-setup:** ignore unknown service names in config.json ([09ea147](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/09ea1478332b5fab57bd54697b1d8c32ec6f1014))
* **dak-setup:** update both mcp_config.json and mcp.json for agy-cli. ([98e3173](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/98e3173a575fc05ddb2261323249bd1d4c7eba92))
* **dak:** add cloud_databases_onboarding skill and evalbench suite to Data Agent Kit. ([05d8b85](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/05d8b85f6a17c50fecf77e175921fbdf3b784625))
* **dak:** check in the notebook/visualization MCP server bundle (mcp/dist/index.js) into source of truth. ([f39934f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f39934f8db344a55d390a8c1f3f919da590e4e29))
* **dak:** proxy MCP resources in the data-agent-kit CLI MCP server. ([a29f288](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a29f28873ff068e323630160a82861f77efd15bf))
* **dak:** register data-agent-kit MCP server in plugin configs and update bundle. ([36cc29f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/36cc29f4d30c38db526d8a7a742da32faca53b9b))
* Define BigFrames as the default Python library for BigQuery data ([59173ba](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/59173ba366e9e866d64c8a8e549dfdf7bfe1cded))
* Duplicate graph-schema component to bigquery skill ([b5bc330](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b5bc330f03758618e63cecd8e47c5f1ac87af2c1))
* Enforce argparse parameterization for Spark scripts in gcp_spark skill ([d0cf7eb](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d0cf7eb914a204a74f8406ad51597101f7764a23))
* Enforce Python standard logging over print() in gcp_spark skill ([29f17a0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/29f17a0843cd1858b96a989ffb4ff2fd7f898b29))
* Feature/codex install update ([#35](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/35)) ([ac4d3b2](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ac4d3b20e35c776ee0c5a5aaffb71b06772b3df5))
* **gcp-dataflow:** add pre-launch checklist and failure guide ([1f125bc](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1f125bc27de5443a34e0d33b552e8546719d85e4))
* **gcp-dataflow:** add RunInference and GPU pipeline guidance ([e1efefe](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e1efefe0990848cd8a7fcffd4bbe8a21921f41f8))
* **gcp-dataflow:** improve skill description ([8f43383](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/8f43383053b4de80302655f85d088aa5c118c9b0))
* gcp-managed-airflow-migration - a new skill for Airflow code migration ([de2d876](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/de2d876d6d3a8f555df2f833b3a2db5ef07d194e))
* **gcp-managed-spark-upgrades:** Add Scala/Java upgrade support to the Spark upgrade skill. ([f1b64ce](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f1b64ce3c88d12e8a2b976d97b759c4e5ee07707))
* **gcp-managed-spark-upgrades:** Add Spark SQL upgrade support. ([2e1eac8](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2e1eac8893cbecc3b38a259bc5b1ad370b4fbeac))
* **gcp-managed-spark-upgrades:** Added PySpark Upgrade Skill for Serverless Spark ([4a63d89](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4a63d899719d39dcea4c7ab292d23fa7e16db5e4))
* **gcp-managed-spark-upgrades:** Isolate concurrent upgrade runs using 12-character `<run_id>`. ([2a61b9f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2a61b9fc2a90c90c14430698bd124bbc41076136))
* **gcp-spark-troubleshooting:** add a route verdict and separate later blockers in RCAs ([c38e452](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c38e452c01160bb168b18487f4017b70f8576632))
* **gcp-spark-troubleshooting:** add answer checks and triage guidance. ([58f6652](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/58f665202d9aa448bdec7d3bffdf0b5a656eee0d))
* **gcp-spark-troubleshooting:** add first-match firewall verdict to the env inspector ([ce7562c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ce7562c2ae4db389f1e2b2d8c48aec65c8660c58))
* **gcp-spark-troubleshooting:** add fix checks and audit-log fallback. ([132bd75](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/132bd75504061846c50563cde2a8734bfbadbe4d))
* **gcp-spark-troubleshooting:** add platform mechanics reference & methodology ([55f5597](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/55f559721792b020438e2ea8fe2e4b8397c47e3e))
* **gcp-spark-troubleshooting:** add read-only Spark environment inspector ([eff0c60](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/eff0c60f6115a6e4a95916fb97de77543e6be3e6))
* **gcp-spark:** add Spark Connect pitfalls for ManagedSparkSession ([b9a8d4d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b9a8d4d244d34fddefbebe72c5b9b5e6847a860b))
* Infer IDE from process tree ([#40](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/40)) ([f3ccd0d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f3ccd0dda4e5d97504e2f90b98376096301f9b01))
* **mcp:** Add BILLING_PROJECT_ID quota header support to CLI MCP proxy ([81806f3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/81806f3099fa15693dcd24a157a1c3884e745e11))
* **mcp:** add Cloud Composer remote MCP server to Data Cloud Agent Kit ([95ba689](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/95ba68993e76f57d7ded2c4103fab26cd7d7f70e))
* **mcp:** add Dataflow remote MCP server to Data Cloud Agent Kit ([8cb199e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/8cb199e8a42185dcad37a265327ab0cf35f5d26c))
* **mcp:** add Dataform remote MCP server to Data Cloud Agent Kit ([f1e2a0c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f1e2a0ca1c41c3b763832bef4c5c042a7dc514d1))
* **mcp:** add Firestore remote MCP server (dak-firestore) ([e5ab3f3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e5ab3f3ac8586472f11edf25bd9e60f640bb38d3))
* **mcp:** Add MCP support for Antigravity (agy) CLI. ([856d2f2](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/856d2f2a78cb28b8359cd038e7c71686b3b6b02a))
* **mcp:** consolidate visualization `render_chart` tool into `data-agent-kit` MCP server ([7d7bbb3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/7d7bbb3362f15eb999cc54d42528f25cd442b6d8))
* **mcp:** replace npx git dependency with relative bundle paths for our plugin MCP servers. ([e502daa](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e502daa24fcb0065f076452c4986dccc524db196))
* **mcp:** route Google Cloud MCP services through bundled Node stdio proxy ([d17797d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d17797deff4205936ad1a578934178b82e55928d))
* Modularize BigQuery skills in data_agent_common ([b29c63a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b29c63acb4e3d7f44b51bc8cb68785bb4d2a170f))
* **orchestration:** update orchestration pipeline schema ([eb5f3e3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/eb5f3e389d8ab56510ea7bf496da96edd02438bd))
* **orchestration:** update orchestration pipelines schema to support AI actions ([fc13f54](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/fc13f5430aa6a24924b746b76409fa3393aaea74))
* **plugin:** support agent plugin spec ([a9b14ea](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a9b14ea88087f59b3d65ce653c9a39a81efaff01)), refs [#198](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/198)
* prompt and configure GCP and BigQuery variables during installation ([#54](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/54)) ([e12d327](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e12d3279b5bd97e88522427510d18dd7a43c1626))
* Remove DB skills, which are just wrappers on MCP toolbox from data agent common. Will add helpful skills once we come up with them. ([a9beba2](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a9beba24337cd4d9994ece7faab4adadd7e19bdb))
* Remove hardcoded secrets from Cloud SQL examples in gcp_spark skill ([682aee5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/682aee5a0e49072a30625ec685820e1a50ec7cda))
* Remove plugin setup config prompts across agents ([1a7a684](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1a7a684c4610f6c1cf35c97d976c1aa8c8e8eed9))
* rename plugin to dak and remove toolbox from mcp server names ([#99](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/99)) ([cb3a6e8](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/cb3a6e85b7b0607c09479216597a92f0dcf693ce))
* Replace `bigquery_graph` skill with `bigquery_graph_author` and `bigquery_graph_query` (graph v2) ([fa97c18](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/fa97c187923c43c27e9f28d57607643b394bef5d))
* separate MCP configurations for Claude and Codex ([#49](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/49)) ([33bbdd9](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/33bbdd95b59610ee503e8ee3f63a761f9f214990))
* Simplify claude user config by removing BigQuery location and ProjectId string. ([44d991f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/44d991fa9ced624181fd7a8b1ed3e26cadb47dfa))
* **skill:** Add cell execution failure handling protocol to notebook guidance ([97892b3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/97892b34edb64185ec8ba8b2cac0e1163a3fded0))
* **skill:** Add guidance for PySpark ML vector slicing and invalid label handling. ([2febf2c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2febf2c3b55b7d2c1760a92f41ca23adefd61810))
* **skill:** guidance for batch submit command ([b53d990](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b53d990a5769228c773ea7dfa184e05d4c432474))
* **skill:** Make gcp-spark trigger for Spark notebook authoring ([4db7383](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4db7383f08d0fcb9718c2e3a8b328e7d5366bd24))
* **skill:** Make sure libraries are not downloaded during notebook generation ([59ff724](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/59ff7248e3f1aff98c8f20de1fd0a8ee43a89802))
* **skills:** Add AlloyDB Omni skills ([94b8582](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/94b858250a5e099daa0ea9803077d0129d06cf14))
* **skills:** Add AlloyDB skills ([fb5bd8b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/fb5bd8b96bbdc5507a32df236efa50df9b5ef638))
* **skills:** add bigquery-entity-resolution skill to Data Agent Kit ([e69159a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e69159a6f45e494b8c51750f44df01e19fb2e11c))
* **skills:** add bigquery-observability, bigquery-optimization, and bigquery-troubleshooting skills to Data Agent Kit ([e2f6401](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e2f6401c77e1cc1fbe1cb27afabb3c83f08db492))
* **skills:** Add Cloud SQL MySQL skills ([7f2442a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/7f2442abee545a2b75cdb3052be2482fb316cdbc))
* **skills:** Add Cloud SQL Postgres skills ([420e3ac](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/420e3ac34deab005668e43a3507db160b760fb05))
* **skills:** Add Cloud SQL SQL Server skills ([7e887d0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/7e887d0836ab4d5e1bfc46307115b43ee2d9d7ec))
* **skills:** add discover-assets skill for Data Agent Kit ([5422f53](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5422f53e4333fe7f6f382be9689a1369dd8198fe))
* **skills:** add discover-assets skill to DAK telemetry and EvalBench ([dbc4600](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/dbc46009ac7ae3067a4a6f9400d6939ddea0a7ff))
* **skills:** Add Firestore Native skills ([f6fa0df](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f6fa0df968b45f4760185135e88e26b76f9c35ca))
* **skills:** add gcp-spark-observability skill and evalbench suite ([751cbb6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/751cbb6f077d77714e1d54a09f8795e7c1a1b70b))
* **skills:** add gcp-spark-troubleshooting skill for Dataproc and Spark diagnostics ([1a044de](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1a044def966656ea161f18d622792ed0f4a7025e))
* **skills:** add github-release-skill and update Copybara reviewers ([ca05037](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ca050377cda6083ffa2be59785fb099150d6428e))
* **skills:** add Knowledge Catalog curate-context skill to Data Agent Kit ([3729647](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/372964786c87a26aae4f2b95fef478a1861c1541))
* **skills:** add managed-mlflow-cli skill for Managed MLflow REST APIs ([a6e4338](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a6e4338d0e8abcca67d1dc858dfc8863a948d56c))
* **skills:** add managed-mlflow-notebook skill for Managed MLflow ([5beacf6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5beacf6de28138c79703a8435ba2bf7eeb4689b9))
* **skills:** add MERGE target partition pruning rules to bigquery-optimization ([bf0a1af](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/bf0a1af737dbeb8ae07cdef133635f4d2c92e8e1))
* **skills:** Add more IDE/environment values for resource attribution environment labels. ([3941694](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3941694cf37f326e81a74eeee514c2163d67c7f6))
* **skills:** add multi-engine execution references (Spanner, Cloud SQL, AlloyDB, Lakehouse) to discover-assets v3 ([ce1ac99](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ce1ac9951d8f9d315d2c4233c38715276c7ea618))
* **skills:** add publisher/license frontmatter to 3 BigQuery skills ([3c285ad](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3c285ad834b88dfcf43edfb320933a7dc8847596))
* **skills:** Add Spanner skills ([c1dc599](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c1dc5990d698da3a9f82af390632d36b1880a2a7))
* **skills:** add Spark optimization guidance as gcp-spark references ([c3cb553](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c3cb553a2282d78ed8776d7af15322f7bb3733c6))
* **skills:** Cap data asset discovery retries and update GCS listing in gcp_spark skill ([5faa2af](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5faa2afec708ef5c3728f2734de23cb8a10ef806))
* **skills:** check MLflow API enablement first and support creating namespaces/registries ([ebee32e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ebee32e688740a21f57d46e8efe7372f6262e612))
* **skills:** Clarify BQ label enforcement rules for resource attribution. ([c16b546](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c16b5465d6dba54f089e8ed8ac83d38ed5cc4aae))
* **skills:** construct Managed MLflow URIs and add flexible notebook templates ([880eeeb](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/880eeeb557a8f5e42d72aa0a3b30aa6cc8b6e919))
* **skills:** delegate resolving-mcp-region-configs to dak-setup ([8b7b086](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/8b7b086429a194e74225841075a93f145a7c2fd9))
* **skills:** Enforce driver memory protection in gcp-spark optimizations ([bccafd5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/bccafd5026d03c56a0ebcf7beb12940805f2d8b1))
* **skills:** fold BigQuery workload monitoring deltas into bigquery-observability and bigquery-troubleshooting ([e5bd77e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e5bd77ecfb348e8df8c4db147dd413d12e455d44))
* **skills:** GCP Managed Spark upgrade SKILL for PySpark job type on Cluster ([6dc2c29](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6dc2c295c9a3385a50d6f35dd7bd37b779d52143))
* **skills:** harden gcp-spark code guidance for production logging, parameterized config, and broadcast joins ([af143c8](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/af143c8f1b30db31e0b078ec10bb98bc235cc7d0))
* **skills:** sync BigQuery observability, optimization, and troubleshooting skills from upstream ([60cc7d6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/60cc7d668ab4dce5d0ede98f212c20d1d6d2c001))
* **skills:** Update bq label flag syntax in resource attribution skills. ([1ff44be](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1ff44bec65a1a7913e772892c9a2542006c584b2))
* **skills:** update curate-context to v7 with OKF v0.3, proposal mode, and delta-only tables ([c456b16](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c456b16ce1121eb74fd6d1c9610233ceac3f42c0))
* **skills:** Update gcloud Dataproc skill guidance for multi-package batch submission and Spanner connector ([4823a3c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4823a3c08e8bd058e6a3cd53d332496dc27c799d))
* **skills:** Update gcp_spark skill for ManagedSparkSession with better instructions ([2e04bb5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2e04bb514b884cb9b19ad987766e22848fcab42a))
* **skills:** update gcp-spark skill to forbid whole-file reads of executed notebooks ([66f0d37](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/66f0d3749f4d79707b8cdd349f5468eaa67d0800))
* **skills:** Update google-cloud-auth-verification with bundled probe and IAM handling ([a891ebc](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a891ebc5aec2812355977ef85e046bd95dc5e472))
* **skills:** Update managing_python_dependencies with pre-flight environment check bundling ([ad94694](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ad94694cb96cbda89fa45e5b18b47cd722bd6645))
* **skill:** Update Iceberg guidelines to favor session templates for notebooks ([764829f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/764829f8640fd6f5c4854cf388ebbc5252b2910d))
* **spark:** read Spark stage data through the Dataproc sparkApplications API ([aa96190](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/aa961905f158620f1d1c40108170e0d071cb8d27))
* split notebook and visualization MCP servers ([#51](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/51)) ([3e4c2d1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3e4c2d16f06c90c44b9c0df51ae8c91ef452d559))
* support AirflowTaskAction (airflowTask) in the gcp_pipeline_orchestration skill ([4e39bd6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4e39bd6d8b3b555a392040e9f76aada6611035e4))
* support notifications.onPipelineSuccess in the gcp_pipeline_orchestration skill ([62b5941](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/62b594101c59ef3499e3932069cff114843c3146))
* support retryPolicy and deprecate executionConfig in the gcp_pipeline_orchestration skill ([b3035b9](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b3035b99e2fb9187b76265159789f81783fe0277))
* support Vertex AI createAndRunCustomJob in the gcp_pipeline_orchestration skill ([3c25afb](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3c25afb1fb10048fefdf15e45222db75b2d31b52))
* Switched managed spark skills to use spark connect to execute cells by default ([fdd2b2a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/fdd2b2ab416772f37dedd4fbfca83b8fc13e8bb5))
* Sync data cloud skills ([#31](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/31)) ([1ff456e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1ff456eee57ddafcf03aa5ab8d600b221a3166c2))
* Sync data cloud skills ([#38](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/38)) ([b3f3350](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b3f3350f112f29d0652336e8686764953239f5c4))
* Syncing data cloud skills ([#24](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/24)) ([152832e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/152832ea769663884df7a43c090175e9134a1c9c))
* Update BigQuery AI skills/references in data_agent_common ([439c66e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/439c66e3c7ea5c4f669d7ca628b65b80af721ccf))
* Update BQ ai_function_best_practices and constraints. ([f4394e1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f4394e1e9de1d877af3238e9d332f0f259aa7bb9))
* Update DAK Skill to support Gemini CLI, Claude Code, and Codex attribution tags ([e1922d8](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e1922d8efb1770ed54d7a9758d3a5f7863b1f5a6))
* Update mcp proxy and telemetry hook script as part of release ([b5484f3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b5484f3e2da64a8e8beb6cac7d827017261ec285))
* update skills from cloudtop ([#70](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/70)) ([f094668](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f0946689ea9b5bd1f1a56225b24d5f5f4da95f87))
* Use @toolbox-sdk/server@latest and remove Windows-specific quoting ([4e51d1c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4e51d1c03cb56e5ca09c90b2fbae6df5dd9dea91))
* viz mcp aggregator ([#21](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/21)) ([400b33b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/400b33b968c839dccb0daa67c3737db73c5cf44b))


### Bug Fixes

* Add BigQuery dataset location discovery to gcp_pipeline_orchestration skill. ([43a6f04](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/43a6f04741f9c5ce7f7a6625e1557f4d33cf1799))
* add missing notebook_guidance skill and fix data-autocleaning markdown formatting ([#6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/6)) ([3461cd9](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3461cd9f044e94cf89b5e90513ebf945e61f8863))
* add plugin "interface" information for codex ([e1c8e9c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e1c8e9c71bfcd515b362ba3ac51813d7467e0f4f))
* **bigtable-basics:** update broken Bigtable SQL reference link. ([191e5b3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/191e5b38a11517f3c996cce9bca43385ed66772c))
* clarify SQL action guidelines for BigQuery and Dataproc engines ([c057fb5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c057fb5cb41fb54328963181a7e3c3dd389f63f4))
* clarify that the environment field is optional for Python actions ([aedd28d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/aedd28dd769c684af83928ab237d64f09e8fc7ad))
* correct issue tracker URLs and broken documentation links ([b030611](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b0306116a4721e4c9d56e33a77e5f034b3e14430)), refs [#460](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/460) [#461](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/461)
* **dak-setup:** install managed-mlflow-notebook as a common skill ([6709828](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6709828736bdf9e9e2ca85e7410fbf194c688b55))
* **dak-setup:** keep ${region} in MCP server URLs when the region is empty ([db7da5b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/db7da5bb13794b517addb921911efc2bd440d49e))
* **dak-setup:** rewrite MCP config when server entries change ([70e0714](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/70e07140768ed0759681f9d46f9a9b7015ab3cc3))
* **dak:** restore default `npx` resolution in package.json bin ([5f4abac](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5f4abac1389462d3703ff8b6e6bbc88c67ca788a))
* Document serving signature requirements for Vertex AI batch prediction with BigQuery sources. ([3039bea](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3039bea08733b06e8bdd5905f571673064e625e4))
* Fix telemetry hook configurations for Codex, Claude Code, and Gemini CLI. ([b93ca2e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b93ca2ea387872d2b7378b0e56671cedf3d32517))
* **gcp-pipeline-orchestration:** require real composer_environment ([158f93f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/158f93f87a88cb7c1830478f97711e638daa3293))
* **gcp-spark:** add Amazon S3 and Azure Blob Storage / ADLS Gen2 support ([44b58bf](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/44b58bfb4ea2ab3b6a8b226150e5abbf0901c44f))
* **gcp-spark:** add Cloud SQL and AlloyDB Socket Factory and IAM auth support ([ce9f362](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ce9f3623c82b4ec6610001f5e27be8c2b7c154f8))
* **gcp-spark:** add parallel JDBC read, custom driver JAR, and Secret Manager patterns ([f1ade85](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f1ade8590219aa1220560f327bdc4ac60bdd102a))
* **gcp-spark:** Ask the user when no data source is named ([79377a4](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/79377a40f3266467cb18d38c6a3c244ca8baf995))
* **gcp-spark:** clarify Remote Kernel Spark session initialization ([2c71b4a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2c71b4aea82880af9d2a94b6d3e7fa60752af556))
* **gcp-spark:** clarify S3A and Azure Storage batch config without _jsc ([3448362](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/344836202384ec715051974c7f660caed226ad76))
* **gcp-spark:** generate Spark Connect init code for google-cloud-spark-connect 2.x ([42ce776](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/42ce776719bf3b1f2420b3efc33938ef2b03a805))
* **gcp-spark:** make notebook syntax check work without language_info ([295e020](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/295e020f7ae8b728a80c018d3332f8e19012967b))
* **gcp-spark:** refine skill description for reliable routing in Claude harnesses ([40358fd](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/40358fd5a6bd86d937b1f2fc20543887c656f382))
* **gcp-spark:** refine skill routing, cluster creation, Spark SQL, and missing-input rules ([4124772](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4124772b9c5d207082e694d5aa0e5e8c1f6973a2))
* **gcp-spark:** rename spark_env virtualenv to venv in gcloud_dataproc.md ([a6a3073](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a6a307383d9a733136250389b1750bcc00f9aeab))
* **gcp-spark:** standardize BigQuery and BigLake Iceberg write patterns ([05d1609](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/05d1609d628122a49454b95e619c2eaf3ce232a1))
* **gcp-spark:** support Spark SQL query files with a [@datacloud](https://github.com/datacloud).settings header ([bc53700](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/bc537009d0ba20722aef251eece6c81cec9249a7))
* **gcp-spark:** update BigQuery SQL query and Spanner read configurations ([b66bf71](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b66bf7175816faecd62c6f439aed899fcf172c96))
* **github:** fix zizmor findings in skills-validate workflows ([dde0852](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/dde0852a31c2fda43a76d249464fb49c994ce03f))
* **github:** remove pull_request_target from skills-validate workflows ([716f429](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/716f429da2671acbb1faaa3944948ff9e86c5cd4))
* **hooks:** Make dak-setup SessionStart hook work in agy CLI ([d045730](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d04573009b7cb5957659ccf8693a5f8ecc1543e4))
* **internal:** Add automatic sanitization / cleaning to external release pipeline and fix existing leak ([ddb8a2e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ddb8a2eb6ce5a837ac7a6f2cfec208f1ccd38b97))
* **managed-mlflow-notebook:** handle Private Preview access errors ([bcbe33c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/bcbe33cb3e428add9c363ba22bddb47a5061b672))
* **mcp-proxy:** Support new mcp server version 2026-07-28 ([142a775](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/142a775708d5595f9d2c223eec9a356131e01560))
* **mcp:** inline cross-spawn into standalone bundle ([#316](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/316)) ([22c27d5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/22c27d5ea7d2695ae042aa7605daee97bfad7237))
* **mcp:** remove static User-Agent headers from MCP configs ([32fd7e1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/32fd7e1c9ff8c9b4d7526a946b85f753e06869f6))
* **orchestration:** validate URL path segments and pin airflowUri host in airflow_trigger.py ([5f7e6bf](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5f7e6bff1fe4cacf52ca29ecedfb47fa6052dfb6))
* Preserve host attribution values when tagging gcloud commands. ([e830e87](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e830e879a1278367e5e45eace4da12b10fcb290c))
* remove default hooks ([1171475](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1171475ffa60507cf06eaa5d9a1b459db467b670))
* restore repository dotfiles and workflows deleted by sync ([#114](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/114)) ([beea04b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/beea04b27a778c95f92134f8140bf5c8b6eb8ab8))
* set correct plugin path in Codex installer script ([#5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/5)) ([64195b6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/64195b605d882cf7a1e634655bc61813b93e650a))
* **skills:** Clarify gcp-spark session init and notebook-guidance kernel scope ([d4bafc3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d4bafc3b0e12597d86973a9a1c102d7b3d435550))
* **skills:** Generalize GCP auth verification pre-flight hierarchy ([fd3ac55](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/fd3ac5583d387b037e1862c042c70635dec6074c))
* **skills:** harden curate-context MCP, IAM, and portability guidance ([e7ff374](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e7ff374420e708898735ec7ac8bd4504d22256bb))
* **skills:** Minimize user prompting for external shell and SQL probing during notebook tasks ([89c4fe5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/89c4fe54d85f1b27eefd79636d8fb5b729d2134f))
* **skills:** Point resolving_mcp_region_configs at the Codex mcp.json that is actually loaded ([117bbd0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/117bbd0178a6d545266d4356151417af42fa701e))
* **skills:** reject unsafe archive entry paths in spark_code_inspector. ([4b4538a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4b4538a56911a32209b6201719ed017c47151bb9))
* **skills:** Remove the google-cloud-auth-verification skill. ([323c760](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/323c7605506bb6e58fd4faa400f1c48219d9a094))
* **skills:** Remove unsupported aliases field from google-cloud-auth-verification frontmatter ([3bc2e21](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3bc2e21d6f847ee6e537a7d44acf2ae7cf24349b))
* **skills:** Sanitize internal references in Data Agent Kit skills ([f1ef383](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f1ef3837625d822fc350792f329a971fe1eb1861))
* **skills:** scope Spark production logging to batch scripts and add notebook rubric ([f24fc90](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f24fc90772a1e1990f03bd428f81b8d71e1aa7d3))
* **skill:** Update notebook-guidance skill for Notebook MCP and reactive checks. ([4ac4d4b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4ac4d4bf8f0a25f39e6d5ddcbeee899551468921))
* **spark:** prevent subprocess hang on early close in spark_gcs_log_reader ([1cdaa72](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1cdaa7274fc6b2d8339e2fb0c77bae844ce6051e))
* support new Codex hook format in plugin.json ([5662c0f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5662c0fecd8572fc1b48e2b82ae6b559c97f70f9))
* Update BigFrames skills to reduce agent confusions. ([deabd80](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/deabd800d918d877be7dc47127f5bc2436a8e6e2))
* Update codex commands version ([#56](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/56)) ([f78aa61](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f78aa61e586f01b45581149bd5b9a2c3f9de70fd))
* Update skill how to query Vertex AI batch prediction outputs in downstream SQL ([8ef4e4b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/8ef4e4b35c4981793766becd1148528c51fec4cc))
* Update skill references and bump version in dataform and dbt. ([879f134](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/879f13499d5566ce2146050c2a8bce44abd69526))
* Update SQL action guidelines for BigQuery and Dataproc engines in orchestration schema and documentation. ([c057fb5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c057fb5cb41fb54328963181a7e3c3dd389f63f4))
* use tags for codex installation scripts ([#52](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/52)) ([6cd5114](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6cd5114531dc807c9b8894b3511bb7b399afabad))
* use v4 tag for setup-node in workflow ([#14](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/14)) ([2d72fff](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2d72fffed3a7f8c14cf2450d03f7895d1de4ab2d))


### Miscellaneous Chores

* force release 0.10.0 ([3dd3f00](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3dd3f00f21ba5209ebd9039dbdbb6c80783b0ccf))
* force release 0.10.1 ([#309](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/309)) ([6c33297](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6c3329771bdb2f118ba288cbba6c4cdb7d105b13))
* force release 0.11.0 ([#334](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/334)) ([c05d738](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c05d738a327be2f3a517c8767f3c65596bb6bf06))
* force release 0.2.0 ([#72](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/72)) ([90311ce](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/90311cea40d6ebac8189fcced17e5b98d384e681))
* force release 0.4.0 ([#93](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/93)) ([23aab90](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/23aab90cf7a198e8481dce1475020e14014a7ebe))
* force release 0.6.1 ([e259079](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e259079e4f5a472d1c162063148da00fdf9b7599))
* force release 0.6.1 ([dbc59f7](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/dbc59f7892b94e3672a526d3eb9d5c865c218a85))
* force release 0.7.0 ([3e89ba0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3e89ba0527440893bcd085aa69fd1943c9e2c576))
* force release 0.7.2 ([62d2f9c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/62d2f9c5504297893251a32ca92ec34c5ae2eb67))
* force release 0.8.0 ([35a2768](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/35a2768d96d7bca6073ec067de92cf066c005ff3))
* force release 1.0.0 ([a26cbd6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a26cbd6f8aa50e7b5b545ba400a083a0aba8c0a5))
* force release 1.1.0 ([cf9f39b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/cf9f39bd068ddab6843ac695b7592589787b320e))
* force release 1.2.0 ([904dc9b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/904dc9bb1940e9f312d2d95126d788d3514759d9))
* force release 1.3.0 ([5f11699](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5f11699b4a6b57a912ebe73888882628e37ae3a9))
* force release 1.4.0 ([96e35ae](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/96e35ae3f7005a10ca9f68bbbd60da7d0820f3de))
* release 0.1.0 ([#44](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/44)) ([770de4e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/770de4ea7ee296bb1f69684eddfc9ed8b5bf76a4))

## [1.4.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/1.3.0...1.4.0) (2026-12-09)


### Features

* Add data validation pre/post upgrade based on synthetic data ([d91a395](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d91a3954ad70da986a17da680dd53b443538432a))
* Add event-log-driven synthetic data generation to Managed Spark upgrades. ([95c5571](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/95c55718a82ca0f01efc9a53aaedc27134439e02))
* Add Managed Spark 4.0 support to upgrade. ([b3dcbc0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b3dcbc029c187e4cfe95f52a4a04e2f4be137a61))
* Add semantic-ontology skill for OSI+G semantic model discovery ([79164ae](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/79164aefac0d710d2c20ebe605115b2e66a7c18f))
* **dak-setup:** ignore unknown service names in config.json ([09ea147](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/09ea1478332b5fab57bd54697b1d8c32ec6f1014))
* **dak-setup:** update both mcp_config.json and mcp.json for agy-cli. ([98e3173](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/98e3173a575fc05ddb2261323249bd1d4c7eba92))
* **gcp-dataflow:** add pre-launch checklist and failure guide ([1f125bc](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1f125bc27de5443a34e0d33b552e8546719d85e4))
* **gcp-dataflow:** add RunInference and GPU pipeline guidance ([e1efefe](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e1efefe0990848cd8a7fcffd4bbe8a21921f41f8))
* **gcp-dataflow:** improve skill description ([8f43383](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/8f43383053b4de80302655f85d088aa5c118c9b0))
* **gcp-managed-spark-upgrades:** Add Spark SQL upgrade support. ([2e1eac8](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2e1eac8893cbecc3b38a259bc5b1ad370b4fbeac))
* **gcp-managed-spark-upgrades:** Isolate concurrent upgrade runs using 12-character `<run_id>`. ([2a61b9f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2a61b9fc2a90c90c14430698bd124bbc41076136))
* **gcp-spark-troubleshooting:** add a route verdict and separate later blockers in RCAs ([c38e452](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c38e452c01160bb168b18487f4017b70f8576632))
* **gcp-spark-troubleshooting:** add answer checks and triage guidance. ([58f6652](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/58f665202d9aa448bdec7d3bffdf0b5a656eee0d))
* **gcp-spark-troubleshooting:** add first-match firewall verdict to the env inspector ([ce7562c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ce7562c2ae4db389f1e2b2d8c48aec65c8660c58))
* **gcp-spark-troubleshooting:** add fix checks and audit-log fallback. ([132bd75](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/132bd75504061846c50563cde2a8734bfbadbe4d))
* **skills:** add bigquery-entity-resolution skill to Data Agent Kit ([e69159a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e69159a6f45e494b8c51750f44df01e19fb2e11c))
* **skills:** add managed-mlflow-cli skill for Managed MLflow REST APIs ([a6e4338](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a6e4338d0e8abcca67d1dc858dfc8863a948d56c))
* **skills:** add managed-mlflow-notebook skill for Managed MLflow ([5beacf6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5beacf6de28138c79703a8435ba2bf7eeb4689b9))
* **skills:** add multi-engine execution references (Spanner, Cloud SQL, AlloyDB, Lakehouse) to discover-assets v3 ([ce1ac99](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ce1ac9951d8f9d315d2c4233c38715276c7ea618))
* **skills:** check MLflow API enablement first and support creating namespaces/registries ([ebee32e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ebee32e688740a21f57d46e8efe7372f6262e612))
* **skills:** construct Managed MLflow URIs and add flexible notebook templates ([880eeeb](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/880eeeb557a8f5e42d72aa0a3b30aa6cc8b6e919))
* **skills:** sync BigQuery observability, optimization, and troubleshooting skills from upstream ([60cc7d6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/60cc7d668ab4dce5d0ede98f212c20d1d6d2c001))
* **skills:** update curate-context to v7 with OKF v0.3, proposal mode, and delta-only tables ([c456b16](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c456b16ce1121eb74fd6d1c9610233ceac3f42c0))


### Bug Fixes

* add plugin "interface" information for codex ([e1c8e9c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e1c8e9c71bfcd515b362ba3ac51813d7467e0f4f))
* **dak-setup:** install managed-mlflow-notebook as a common skill ([6709828](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6709828736bdf9e9e2ca85e7410fbf194c688b55))
* **gcp-pipeline-orchestration:** require real composer_environment ([158f93f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/158f93f87a88cb7c1830478f97711e638daa3293))
* **gcp-spark:** clarify S3A and Azure Storage batch config without _jsc ([3448362](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/344836202384ec715051974c7f660caed226ad76))
* **gcp-spark:** make notebook syntax check work without language_info ([295e020](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/295e020f7ae8b728a80c018d3332f8e19012967b))
* **gcp-spark:** support Spark SQL query files with a [@datacloud](https://github.com/datacloud).settings header ([bc53700](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/bc537009d0ba20722aef251eece6c81cec9249a7))
* **github:** fix zizmor findings in skills-validate workflows ([dde0852](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/dde0852a31c2fda43a76d249464fb49c994ce03f))
* **managed-mlflow-notebook:** handle Private Preview access errors ([bcbe33c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/bcbe33cb3e428add9c363ba22bddb47a5061b672))
* **mcp:** remove static User-Agent headers from MCP configs ([32fd7e1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/32fd7e1c9ff8c9b4d7526a946b85f753e06869f6))
* **orchestration:** validate URL path segments and pin airflowUri host in airflow_trigger.py ([5f7e6bf](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5f7e6bff1fe4cacf52ca29ecedfb47fa6052dfb6))
* **skills:** Clarify gcp-spark session init and notebook-guidance kernel scope ([d4bafc3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d4bafc3b0e12597d86973a9a1c102d7b3d435550))
* **skills:** reject unsafe archive entry paths in spark_code_inspector. ([4b4538a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4b4538a56911a32209b6201719ed017c47151bb9))
* **skill:** Update notebook-guidance skill for Notebook MCP and reactive checks. ([4ac4d4b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4ac4d4bf8f0a25f39e6d5ddcbeee899551468921))
* **spark:** prevent subprocess hang on early close in spark_gcs_log_reader ([1cdaa72](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1cdaa7274fc6b2d8339e2fb0c77bae844ce6051e))
* support new Codex hook format in plugin.json ([5662c0f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5662c0fecd8572fc1b48e2b82ae6b559c97f70f9))


### Miscellaneous Chores

* force release 1.4.0 ([96e35ae](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/96e35ae3f7005a10ca9f68bbbd60da7d0820f3de))

## [1.3.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/1.2.0...1.3.0) (2026-11-11)


### Features

* **gcp-managed-spark-upgrades:** Add Scala/Java upgrade support to the Spark upgrade skill. ([f1b64ce](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f1b64ce3c88d12e8a2b976d97b759c4e5ee07707))
* **gcp-spark-troubleshooting:** add platform mechanics reference & methodology ([55f5597](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/55f559721792b020438e2ea8fe2e4b8397c47e3e))
* **gcp-spark-troubleshooting:** add read-only Spark environment inspector ([eff0c60](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/eff0c60f6115a6e4a95916fb97de77543e6be3e6))
* **mcp:** add Cloud Composer remote MCP server to Data Cloud Agent Kit ([95ba689](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/95ba68993e76f57d7ded2c4103fab26cd7d7f70e))
* **mcp:** add Dataform remote MCP server to Data Cloud Agent Kit ([f1e2a0c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f1e2a0ca1c41c3b763832bef4c5c042a7dc514d1))
* **skills:** add discover-assets skill for Data Agent Kit ([5422f53](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5422f53e4333fe7f6f382be9689a1369dd8198fe))
* **skills:** add discover-assets skill to DAK telemetry and EvalBench ([dbc4600](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/dbc46009ac7ae3067a4a6f9400d6939ddea0a7ff))
* **skills:** add Knowledge Catalog curate-context skill to Data Agent Kit ([3729647](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/372964786c87a26aae4f2b95fef478a1861c1541))
* **skills:** add MERGE target partition pruning rules to bigquery-optimization ([bf0a1af](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/bf0a1af737dbeb8ae07cdef133635f4d2c92e8e1))
* **skills:** delegate resolving-mcp-region-configs to dak-setup ([8b7b086](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/8b7b086429a194e74225841075a93f145a7c2fd9))
* support AirflowTaskAction (airflowTask) in the gcp_pipeline_orchestration skill ([4e39bd6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4e39bd6d8b3b555a392040e9f76aada6611035e4))
* support retryPolicy and deprecate executionConfig in the gcp_pipeline_orchestration skill ([b3035b9](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b3035b99e2fb9187b76265159789f81783fe0277))


### Bug Fixes

* correct issue tracker URLs and broken documentation links ([b030611](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b0306116a4721e4c9d56e33a77e5f034b3e14430)), refs [#460](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/460) [#461](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/461)
* **dak-setup:** rewrite MCP config when server entries change ([70e0714](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/70e07140768ed0759681f9d46f9a9b7015ab3cc3))
* **gcp-spark:** generate Spark Connect init code for google-cloud-spark-connect 2.x ([42ce776](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/42ce776719bf3b1f2420b3efc33938ef2b03a805))
* **gcp-spark:** refine skill routing, cluster creation, Spark SQL, and missing-input rules ([4124772](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4124772b9c5d207082e694d5aa0e5e8c1f6973a2))
* **mcp-proxy:** Support new mcp server version 2026-07-28 ([142a775](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/142a775708d5595f9d2c223eec9a356131e01560))
* **skills:** harden curate-context MCP, IAM, and portability guidance ([e7ff374](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e7ff374420e708898735ec7ac8bd4504d22256bb))


### Miscellaneous Chores

* force release 1.3.0 ([5f11699](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5f11699b4a6b57a912ebe73888882628e37ae3a9))

## [1.2.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/1.1.0...1.2.0) (2026-10-29)


### Features

* **dak:** add cloud_databases_onboarding skill and evalbench suite to Data Agent Kit. ([05d8b85](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/05d8b85f6a17c50fecf77e175921fbdf3b784625))
* **dak:** proxy MCP resources in the data-agent-kit CLI MCP server. ([a29f288](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a29f28873ff068e323630160a82861f77efd15bf))
* **dak:** register data-agent-kit MCP server in plugin configs and update bundle. ([36cc29f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/36cc29f4d30c38db526d8a7a742da32faca53b9b))
* **gcp-managed-spark-upgrades:** Added PySpark Upgrade Skill for Serverless Spark ([4a63d89](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4a63d899719d39dcea4c7ab292d23fa7e16db5e4))
* **mcp:** add Firestore remote MCP server (dak-firestore) ([e5ab3f3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e5ab3f3ac8586472f11edf25bd9e60f640bb38d3))
* **mcp:** consolidate visualization `render_chart` tool into `data-agent-kit` MCP server ([7d7bbb3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/7d7bbb3362f15eb999cc54d42528f25cd442b6d8))
* **skills:** add bigquery-observability, bigquery-optimization, and bigquery-troubleshooting skills to Data Agent Kit ([e2f6401](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e2f6401c77e1cc1fbe1cb27afabb3c83f08db492))
* **skills:** add gcp-spark-observability skill and evalbench suite ([751cbb6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/751cbb6f077d77714e1d54a09f8795e7c1a1b70b))
* **skills:** fold BigQuery workload monitoring deltas into bigquery-observability and bigquery-troubleshooting ([e5bd77e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e5bd77ecfb348e8df8c4db147dd413d12e455d44))
* support notifications.onPipelineSuccess in the gcp_pipeline_orchestration skill ([62b5941](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/62b594101c59ef3499e3932069cff114843c3146))
* support Vertex AI createAndRunCustomJob in the gcp_pipeline_orchestration skill ([3c25afb](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3c25afb1fb10048fefdf15e45222db75b2d31b52))
* Update BigQuery AI skills/references in data_agent_common ([439c66e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/439c66e3c7ea5c4f669d7ca628b65b80af721ccf))


### Bug Fixes

* **bigtable-basics:** update broken Bigtable SQL reference link. ([191e5b3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/191e5b38a11517f3c996cce9bca43385ed66772c))
* **gcp-spark:** add Amazon S3 and Azure Blob Storage / ADLS Gen2 support ([44b58bf](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/44b58bfb4ea2ab3b6a8b226150e5abbf0901c44f))
* **gcp-spark:** add Cloud SQL and AlloyDB Socket Factory and IAM auth support ([ce9f362](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ce9f3623c82b4ec6610001f5e27be8c2b7c154f8))
* **gcp-spark:** add parallel JDBC read, custom driver JAR, and Secret Manager patterns ([f1ade85](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f1ade8590219aa1220560f327bdc4ac60bdd102a))
* **gcp-spark:** Ask the user when no data source is named ([79377a4](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/79377a40f3266467cb18d38c6a3c244ca8baf995))
* **gcp-spark:** clarify Remote Kernel Spark session initialization ([2c71b4a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2c71b4aea82880af9d2a94b6d3e7fa60752af556))
* **gcp-spark:** refine skill description for reliable routing in Claude harnesses ([40358fd](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/40358fd5a6bd86d937b1f2fc20543887c656f382))
* **internal:** Add automatic sanitization / cleaning to external release pipeline and fix existing leak ([ddb8a2e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ddb8a2eb6ce5a837ac7a6f2cfec208f1ccd38b97))
* **skills:** Remove the google-cloud-auth-verification skill. ([323c760](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/323c7605506bb6e58fd4faa400f1c48219d9a094))


### Miscellaneous Chores

* force release 1.2.0 ([904dc9b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/904dc9bb1940e9f312d2d95126d788d3514759d9))

## [1.1.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/1.0.0...1.1.0) (2026-10-13)


### Features

* **dak:** check in the notebook/visualization MCP server bundle (mcp/dist/index.js) into source of truth. ([f39934f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f39934f8db344a55d390a8c1f3f919da590e4e29))
* **skill:** Make gcp-spark trigger for Spark notebook authoring ([4db7383](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4db7383f08d0fcb9718c2e3a8b328e7d5366bd24))
* **skills:** add publisher/license frontmatter to 3 BigQuery skills ([3c285ad](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3c285ad834b88dfcf43edfb320933a7dc8847596))
* **spark:** read Spark stage data through the Dataproc sparkApplications API ([aa96190](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/aa961905f158620f1d1c40108170e0d071cb8d27))


### Bug Fixes

* **dak-setup:** keep ${region} in MCP server URLs when the region is empty ([db7da5b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/db7da5bb13794b517addb921911efc2bd440d49e))
* **gcp-spark:** standardize BigQuery and BigLake Iceberg write patterns ([05d1609](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/05d1609d628122a49454b95e619c2eaf3ce232a1))
* **gcp-spark:** update BigQuery SQL query and Spanner read configurations ([b66bf71](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b66bf7175816faecd62c6f439aed899fcf172c96))
* **skills:** Minimize user prompting for external shell and SQL probing during notebook tasks ([89c4fe5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/89c4fe54d85f1b27eefd79636d8fb5b729d2134f))
* **skills:** scope Spark production logging to batch scripts and add notebook rubric ([f24fc90](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f24fc90772a1e1990f03bd428f81b8d71e1aa7d3))


### Miscellaneous Chores

* force release 1.1.0 ([cf9f39b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/cf9f39bd068ddab6843ac695b7592589787b320e))

## [1.0.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.11.0...1.0.0) (2026-09-29)


### Features

* add DAK setup script ([6003384](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6003384158243bba4f24f6c977216a75bab19e09))
* Add onboarding support for Codex and Agy CLI. ([36720b7](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/36720b7a35c2f894be53a8fb4a80cc2f9b629b3c))
* Cleanup Claude and Codex plugin configs. ([d5357d1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d5357d1016a7a5ccdb0df2920e0e507faf9e8d5b))
* **dak-setup:** add DAK plugin setup skill and CLI bundle ([ca53915](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ca53915c64b8eb2c7b6bd4fb336987ca421c5a2e))
* Define BigFrames as the default Python library for BigQuery data ([59173ba](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/59173ba366e9e866d64c8a8e549dfdf7bfe1cded))
* **mcp:** Add BILLING_PROJECT_ID quota header support to CLI MCP proxy ([81806f3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/81806f3099fa15693dcd24a157a1c3884e745e11))
* Remove plugin setup config prompts across agents ([1a7a684](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1a7a684c4610f6c1cf35c97d976c1aa8c8e8eed9))
* Replace `bigquery_graph` skill with `bigquery_graph_author` and `bigquery_graph_query` (graph v2) ([fa97c18](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/fa97c187923c43c27e9f28d57607643b394bef5d))
* **skill:** Add cell execution failure handling protocol to notebook guidance ([97892b3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/97892b34edb64185ec8ba8b2cac0e1163a3fded0))
* **skill:** Add guidance for PySpark ML vector slicing and invalid label handling. ([2febf2c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2febf2c3b55b7d2c1760a92f41ca23adefd61810))
* **skill:** guidance for batch submit command ([b53d990](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b53d990a5769228c773ea7dfa184e05d4c432474))
* **skill:** Make sure libraries are not downloaded during notebook generation ([59ff724](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/59ff7248e3f1aff98c8f20de1fd0a8ee43a89802))
* **skills:** add gcp-spark-troubleshooting skill for Dataproc and Spark diagnostics ([1a044de](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1a044def966656ea161f18d622792ed0f4a7025e))
* **skills:** add Spark optimization guidance as gcp-spark references ([c3cb553](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c3cb553a2282d78ed8776d7af15322f7bb3733c6))
* **skills:** Cap data asset discovery retries and update GCS listing in gcp_spark skill ([5faa2af](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5faa2afec708ef5c3728f2734de23cb8a10ef806))
* **skills:** Enforce driver memory protection in gcp-spark optimizations ([bccafd5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/bccafd5026d03c56a0ebcf7beb12940805f2d8b1))
* **skills:** GCP Managed Spark upgrade SKILL for PySpark job type on Cluster ([6dc2c29](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6dc2c295c9a3385a50d6f35dd7bd37b779d52143))
* **skills:** harden gcp-spark code guidance for production logging, parameterized config, and broadcast joins ([af143c8](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/af143c8f1b30db31e0b078ec10bb98bc235cc7d0))
* **skills:** Update gcloud Dataproc skill guidance for multi-package batch submission and Spanner connector ([4823a3c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4823a3c08e8bd058e6a3cd53d332496dc27c799d))
* **skills:** Update gcp_spark skill for ManagedSparkSession with better instructions ([2e04bb5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/2e04bb514b884cb9b19ad987766e22848fcab42a))
* **skills:** update gcp-spark skill to forbid whole-file reads of executed notebooks ([66f0d37](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/66f0d3749f4d79707b8cdd349f5468eaa67d0800))
* **skill:** Update Iceberg guidelines to favor session templates for notebooks ([764829f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/764829f8640fd6f5c4854cf388ebbc5252b2910d))


### Bug Fixes

* clarify SQL action guidelines for BigQuery and Dataproc engines ([c057fb5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c057fb5cb41fb54328963181a7e3c3dd389f63f4))
* clarify that the environment field is optional for Python actions ([aedd28d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/aedd28dd769c684af83928ab237d64f09e8fc7ad))
* **dak:** restore default `npx` resolution in package.json bin ([5f4abac](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/5f4abac1389462d3703ff8b6e6bbc88c67ca788a))
* Document serving signature requirements for Vertex AI batch prediction with BigQuery sources. ([3039bea](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3039bea08733b06e8bdd5905f571673064e625e4))
* **gcp-spark:** rename spark_env virtualenv to venv in gcloud_dataproc.md ([a6a3073](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a6a307383d9a733136250389b1750bcc00f9aeab))
* **hooks:** Make dak-setup SessionStart hook work in agy CLI ([d045730](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d04573009b7cb5957659ccf8693a5f8ecc1543e4))
* **skills:** Point resolving_mcp_region_configs at the Codex mcp.json that is actually loaded ([117bbd0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/117bbd0178a6d545266d4356151417af42fa701e))
* **skills:** Sanitize internal references in Data Agent Kit skills ([f1ef383](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f1ef3837625d822fc350792f329a971fe1eb1861))
* Update skill how to query Vertex AI batch prediction outputs in downstream SQL ([8ef4e4b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/8ef4e4b35c4981793766becd1148528c51fec4cc))
* Update SQL action guidelines for BigQuery and Dataproc engines in orchestration schema and documentation. ([c057fb5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c057fb5cb41fb54328963181a7e3c3dd389f63f4))


### Miscellaneous Chores

* force release 1.0.0 ([a26cbd6](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a26cbd6f8aa50e7b5b545ba400a083a0aba8c0a5))

## [0.11.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.10.1...0.11.0) (2026-09-11)


### Features

* **mcp:** Add MCP support for Antigravity (agy) CLI. ([856d2f2](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/856d2f2a78cb28b8359cd038e7c71686b3b6b02a))
* **mcp:** replace npx git dependency with relative bundle paths for our plugin MCP servers. ([e502daa](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e502daa24fcb0065f076452c4986dccc524db196))
* Switched managed spark skills to use spark connect to execute cells by default ([fdd2b2a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/fdd2b2ab416772f37dedd4fbfca83b8fc13e8bb5))
* Update mcp proxy and telemetry hook script as part of release ([b5484f3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b5484f3e2da64a8e8beb6cac7d827017261ec285))


### Bug Fixes

* Add BigQuery dataset location discovery to gcp_pipeline_orchestration skill. ([43a6f04](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/43a6f04741f9c5ce7f7a6625e1557f4d33cf1799))
* **mcp:** inline cross-spawn into standalone bundle ([#316](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/316)) ([22c27d5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/22c27d5ea7d2695ae042aa7605daee97bfad7237))


### Miscellaneous Chores

* force release 0.11.0 ([#334](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/334)) ([c05d738](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c05d738a327be2f3a517c8767f3c65596bb6bf06))

## [0.10.1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.10.0...0.10.1) (2026-09-04)


### Features

* add Bigtable basics skill and EvalBench test cases to DAK ([e06c822](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e06c822566e46f0d3ccebc969550dd75cc24f944))
* Add resolving-mcp-region-configs skill to Data Agent Common ([0878ed8](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/0878ed83ce665501651c0fd1e5283b135c3e4dd2))
* Add Spark 4.0 BigQuery connector coordinates to gcp-spark skill ([e86233d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e86233ddaeee10a10ffcdc564bc792a46cd85944))
* **mcp:** route Google Cloud MCP services through bundled Node stdio proxy ([d17797d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d17797deff4205936ad1a578934178b82e55928d))
* Simplify claude user config by removing BigQuery location and ProjectId string. ([44d991f](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/44d991fa9ced624181fd7a8b1ed3e26cadb47dfa))
* **skills:** Update managing_python_dependencies with pre-flight environment check bundling ([ad94694](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ad94694cb96cbda89fa45e5b18b47cd722bd6645))


### Bug Fixes

* Update BigFrames skills to reduce agent confusions. ([deabd80](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/deabd800d918d877be7dc47127f5bc2436a8e6e2))


### Miscellaneous Chores

* force release 0.10.1 ([#309](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/309)) ([6c33297](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6c3329771bdb2f118ba288cbba6c4cdb7d105b13))

## [0.10.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.8.0...0.10.0) (2026-08-31)


### Features

* Add semantic schema mapping skill for ontology driven data engineering ([f015039](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f01503992d4308bcc90792b7aa2ae35a1653f3ee))
* Add Spark Connect session lifecycle guide with DataprocSparkSession to gcp_spark skill ([b977284](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b97728471647bc2eaf38ce49022c8414caa5de5a))
* Avoid redundant cluster creation for serverless batch jobs in gcp_spark skill ([15d9e27](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/15d9e272522613e49a6b0853b5d677ae4d287376))
* Enforce argparse parameterization for Spark scripts in gcp_spark skill ([d0cf7eb](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/d0cf7eb914a204a74f8406ad51597101f7764a23))
* Enforce Python standard logging over print() in gcp_spark skill ([29f17a0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/29f17a0843cd1858b96a989ffb4ff2fd7f898b29))
* **orchestration:** update orchestration pipeline schema ([eb5f3e3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/eb5f3e389d8ab56510ea7bf496da96edd02438bd))
* **orchestration:** update orchestration pipelines schema to support AI actions ([fc13f54](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/fc13f5430aa6a24924b746b76409fa3393aaea74))
* Remove hardcoded secrets from Cloud SQL examples in gcp_spark skill ([682aee5](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/682aee5a0e49072a30625ec685820e1a50ec7cda))
* **skills:** Update google-cloud-auth-verification with bundled probe and IAM handling ([a891ebc](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a891ebc5aec2812355977ef85e046bd95dc5e472))
* Use @toolbox-sdk/server@latest and remove Windows-specific quoting ([4e51d1c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/4e51d1c03cb56e5ca09c90b2fbae6df5dd9dea91))


### Bug Fixes

* Preserve host attribution values when tagging gcloud commands. ([e830e87](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e830e879a1278367e5e45eace4da12b10fcb290c))
* **skills:** Generalize GCP auth verification pre-flight hierarchy ([fd3ac55](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/fd3ac5583d387b037e1862c042c70635dec6074c))
* **skills:** Remove unsupported aliases field from google-cloud-auth-verification frontmatter ([3bc2e21](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3bc2e21d6f847ee6e537a7d44acf2ae7cf24349b))


### Miscellaneous Chores

* force release 0.10.0 ([3dd3f00](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3dd3f00f21ba5209ebd9039dbdbb6c80783b0ccf))

## [0.8.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.7.2...0.8.0) (2026-08-07)


### Features

* **plugin:** support agent plugin spec ([a9b14ea](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a9b14ea88087f59b3d65ce653c9a39a81efaff01)), refs [#198](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/198)


### Miscellaneous Chores

* force release 0.8.0 ([35a2768](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/35a2768d96d7bca6073ec067de92cf066c005ff3))

## [0.7.2](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.7.1...0.7.2) (2026-07-28)


### Features

* **skills:** Clarify BQ label enforcement rules for resource attribution. ([c16b546](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c16b5465d6dba54f089e8ed8ac83d38ed5cc4aae))
* **skills:** Update bq label flag syntax in resource attribution skills. ([1ff44be](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1ff44bec65a1a7913e772892c9a2542006c584b2))


### Miscellaneous Chores

* force release 0.7.2 ([62d2f9c](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/62d2f9c5504297893251a32ca92ec34c5ae2eb67))

## [0.7.1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.7.0...0.7.1) (2026-07-27)


### Bug Fixes

* remove default hooks ([1171475](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/1171475ffa60507cf06eaa5d9a1b459db467b670))

## [0.7.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.6.1...0.7.0) (2026-07-24)


### Features

* Add AI.AGG function to Data Agent Kit ([9431ff2](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/9431ff2d66468dcbe578499367699eba6cf03af3))
* Bigtable MCP support ([26f175e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/26f175e8e3f29a5e4103a05a102a522a5dcd7861)), refs [#146](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/146)
* Bigtable MCP support ([c58f5e9](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c58f5e9d98d9cf94052d049712af8d27e03be5c8)), refs [#146](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/146)
* Modularize BigQuery skills in data_agent_common ([b29c63a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b29c63acb4e3d7f44b51bc8cb68785bb4d2a170f))
* Remove DB skills, which are just wrappers on MCP toolbox from data agent common. Will add helpful skills once we come up with them. ([a9beba2](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/a9beba24337cd4d9994ece7faab4adadd7e19bdb))
* **skills:** Add more IDE/environment values for resource attribution environment labels. ([3941694](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3941694cf37f326e81a74eeee514c2163d67c7f6))
* Update BQ ai_function_best_practices and constraints. ([f4394e1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f4394e1e9de1d877af3238e9d332f0f259aa7bb9))


### Bug Fixes

* Fix telemetry hook configurations for Codex, Claude Code, and Gemini CLI. ([b93ca2e](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b93ca2ea387872d2b7378b0e56671cedf3d32517))
* Update skill references and bump version in dataform and dbt. ([879f134](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/879f13499d5566ce2146050c2a8bce44abd69526))


### Miscellaneous Chores

* force release 0.7.0 ([3e89ba0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3e89ba0527440893bcd085aa69fd1943c9e2c576))

## [0.6.1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.4.0...0.6.1) (2026-07-10)


### Features

* Duplicate graph-schema component to bigquery skill ([b5bc330](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b5bc330f03758618e63cecd8e47c5f1ac87af2c1))
* gcp-managed-airflow-migration - a new skill for Airflow code migration ([de2d876](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/de2d876d6d3a8f555df2f833b3a2db5ef07d194e))
* rename plugin to dak and remove toolbox from mcp server names ([#99](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/99)) ([cb3a6e8](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/cb3a6e85b7b0607c09479216597a92f0dcf693ce))
* **skills:** Add AlloyDB Omni skills ([94b8582](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/94b858250a5e099daa0ea9803077d0129d06cf14))
* **skills:** Add AlloyDB skills ([fb5bd8b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/fb5bd8b96bbdc5507a32df236efa50df9b5ef638))
* **skills:** Add Cloud SQL MySQL skills ([7f2442a](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/7f2442abee545a2b75cdb3052be2482fb316cdbc))
* **skills:** Add Cloud SQL Postgres skills ([420e3ac](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/420e3ac34deab005668e43a3507db160b760fb05))
* **skills:** Add Cloud SQL SQL Server skills ([7e887d0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/7e887d0836ab4d5e1bfc46307115b43ee2d9d7ec))
* **skills:** Add Firestore Native skills ([f6fa0df](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f6fa0df968b45f4760185135e88e26b76f9c35ca))
* **skills:** add github-release-skill and update Copybara reviewers ([ca05037](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ca050377cda6083ffa2be59785fb099150d6428e))
* **skills:** Add Spanner skills ([c1dc599](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/c1dc5990d698da3a9f82af390632d36b1880a2a7))
* Update DAK Skill to support Gemini CLI, Claude Code, and Codex attribution tags ([e1922d8](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e1922d8efb1770ed54d7a9758d3a5f7863b1f5a6))


### Bug Fixes

* restore repository dotfiles and workflows deleted by sync ([#114](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/114)) ([beea04b](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/beea04b27a778c95f92134f8140bf5c8b6eb8ab8))


### Miscellaneous Chores

* force release 0.6.1 ([e259079](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e259079e4f5a472d1c162063148da00fdf9b7599))
* force release 0.6.1 ([dbc59f7](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/dbc59f7892b94e3672a526d3eb9d5c865c218a85))

## [0.4.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.2.0...0.4.0) (2026-06-11)


### Miscellaneous Chores

* force release 0.4.0 ([#93](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/93)) ([23aab90](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/23aab90cf7a198e8481dce1475020e14014a7ebe))

## [0.2.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.1.4...0.2.0) (2026-05-15)


### Features

* update skills from cloudtop ([#70](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/70)) ([f094668](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f0946689ea9b5bd1f1a56225b24d5f5f4da95f87))


### Miscellaneous Chores

* force release 0.2.0 ([#72](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/72)) ([90311ce](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/90311cea40d6ebac8189fcced17e5b98d384e681))

## [0.1.4](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.1.3...0.1.4) (2026-05-07)


### Features

* prompt and configure GCP and BigQuery variables during installation ([#54](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/54)) ([e12d327](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/e12d3279b5bd97e88522427510d18dd7a43c1626))

## [0.1.3](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.1.2...0.1.3) (2026-05-06)


### Bug Fixes

* Update codex commands version ([#56](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/56)) ([f78aa61](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f78aa61e586f01b45581149bd5b9a2c3f9de70fd))

## [0.1.2](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.1.1...0.1.2) (2026-05-04)


### Features

* split notebook and visualization MCP servers ([#51](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/51)) ([3e4c2d1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/3e4c2d16f06c90c44b9c0df51ae8c91ef452d559))


### Bug Fixes

* use tags for codex installation scripts ([#52](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/52)) ([6cd5114](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/6cd5114531dc807c9b8894b3511bb7b399afabad))

## [0.1.1](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.1.0...0.1.1) (2026-04-28)


### Features

* separate MCP configurations for Claude and Codex ([#49](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/49)) ([33bbdd9](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/33bbdd95b59610ee503e8ee3f63a761f9f214990))

## [0.1.0](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/compare/0.1.8...0.1.0) (2026-04-20)


### Features

* Feature/codex install update ([#35](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/35)) ([ac4d3b2](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/ac4d3b20e35c776ee0c5a5aaffb71b06772b3df5))
* Infer IDE from process tree ([#40](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/40)) ([f3ccd0d](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/f3ccd0dda4e5d97504e2f90b98376096301f9b01))
* Sync data cloud skills ([#38](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/issues/38)) ([b3f3350](https://github.com/GoogleCloudPlatform/data-agent-kit-plugin/commit/b3f3350f112f29d0652336e8686764953239f5c4))
