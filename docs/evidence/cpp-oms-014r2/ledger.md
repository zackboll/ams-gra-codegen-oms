| Language | Campaign | Broker | UCI | Toolchain | Tests | Expected / observed layer | Result | Exit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| broker | admission-400+8 corrected-53393423 | corrected-53393423 | 2.5+2.6 | rustc 1.95.0 | 400 verdicts + 8 Close | exact verdict per case / from evidence | FAIL | n/a |
| broker | admission-400+8 baseline e38f61d8 | baseline e38f61d8 | 2.5+2.6 | rustc 1.95.0 | 400 verdicts + 8 Close | exact verdict per case / from evidence | FAIL | n/a |
| c++ | cpp-011-verified-wss-baseline | baseline e38f61d8 | 2.5+2.6 | g++-14, clang++-19 | CPP-OMS-011 + ASan/UBSan + TSan probe | original expectations / from evidence | FAIL | n/a |
| ada | ada-task100-default-14 | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 | Task100 WebSocket transport (6 real-broker cells) | transport, no facet dependency / from evidence | FAIL | n/a |
| ada | ada-task100-default-16 | baseline e38f61d8 | 2.5+2.6 | GNAT 16.1.0 | Task100 WebSocket transport (6 real-broker cells) | transport, no facet dependency / from evidence | FAIL | n/a |
| ada | ada-task100-corrected-14 | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 | Task100 WebSocket transport (6 real-broker cells) | transport, no facet dependency / from evidence | FAIL | n/a |
| ada | ada-task100-corrected-16 | corrected-53393423 | 2.5+2.6 | GNAT 16.1.0 | Task100 WebSocket transport (6 real-broker cells) | transport, no facet dependency / from evidence | FAIL | n/a |
| rust+python | rust-ordinary-corrected | corrected-53393423 | 2.5+2.6 | rustc 1.95.0; CPython 3.11.17/3.13.16 | full ordinary runner; Python registered+owned 3.11/3.13 normal/-O | by verified identity / from evidence | FAIL | n/a |
| rust+python | rust-ordinary-baseline | baseline e38f61d8 | 2.5+2.6 | rustc 1.95.0; CPython 3.11.17/3.13.16 | full ordinary runner (no selector variables) | original expectations / from evidence | FAIL | n/a |
| c++ | cpp-003-real-log-sleet-corrected | corrected-53393423 | 2.5+2.6 | g++-14 / clang++-19; Boost 1.83 | CPP-OMS-003 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-004-position-report-corrected | corrected-53393423 | 2.5+2.6 | g++-14 / clang++-19; Boost 1.83 | CPP-OMS-004 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-005-amti-settings-corrected | corrected-53393423 | 2.5+2.6 | g++-14 / clang++-19; Boost 1.83 | CPP-OMS-005 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-008-log-client-corrected | corrected-53393423 | 2.5+2.6 | g++-14 / clang++-19; Boost 1.83 | CPP-OMS-008 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-client-g++-corrected | corrected-53393423 | 2.5+2.6 | g++ | CPP-OMS-009/010/012/013 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-client-clang++-corrected | corrected-53393423 | 2.5+2.6 | clang++ | CPP-OMS-009/010/012/013 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-003-real-log-sleet-baseline | baseline e38f61d8 | 2.5+2.6 | g++-14 / clang++-19; Boost 1.83 | CPP-OMS-003 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-004-position-report-baseline | baseline e38f61d8 | 2.5+2.6 | g++-14 / clang++-19; Boost 1.83 | CPP-OMS-004 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-005-amti-settings-baseline | baseline e38f61d8 | 2.5+2.6 | g++-14 / clang++-19; Boost 1.83 | CPP-OMS-005 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-008-log-client-baseline | baseline e38f61d8 | 2.5+2.6 | g++-14 / clang++-19; Boost 1.83 | CPP-OMS-008 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-client-g++-baseline | baseline e38f61d8 | 2.5+2.6 | g++ | CPP-OMS-009/010/012 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-client-clang++-baseline | baseline e38f61d8 | 2.5+2.6 | clang++ | CPP-OMS-009/010/012 | by verified identity / from evidence | FAIL | n/a |
| c++ | cpp-011-verified-wss-corrected | corrected-53393423 | 2.5+2.6 | g++-14, clang++-19 | CPP-OMS-011 + ASan/UBSan + TSan probe | BROKER_REJECTED + independent-decoder-recovery / from evidence | FAIL | n/a |
| ada | ada-task101-default-14 | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 | Task101 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task101-default-16 | baseline e38f61d8 | 2.5+2.6 | GNAT 16.1.0 | Task101 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task101-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0 | Task101 replay of both GNAT campaigns | BROKER_REJECTED + independent-peer decoder / from evidence | FAIL | n/a |
| ada | ada-task102-default-14 | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 | Task102 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task102-default-16 | baseline e38f61d8 | 2.5+2.6 | GNAT 16.1.0 | Task102 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task102-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0 | Task102 replay of both GNAT campaigns | BROKER_REJECTED + independent-peer decoder / from evidence | FAIL | n/a |
| ada | ada-task103-default-14 | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 | Task103 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task103-default-16 | baseline e38f61d8 | 2.5+2.6 | GNAT 16.1.0 | Task103 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task103-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0 | Task103 replay of both GNAT campaigns | BROKER_REJECTED + independent-peer decoder / from evidence | FAIL | n/a |
| ada | ada-task104-default-14 | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 | Task104 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task104-default-16 | baseline e38f61d8 | 2.5+2.6 | GNAT 16.1.0 | Task104 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task104-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0 | Task104 replay of both GNAT campaigns | BROKER_REJECTED + independent-peer decoder / from evidence | FAIL | n/a |
| ada | ada-task105-default-14 | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 | Task105 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task105-default-16 | baseline e38f61d8 | 2.5+2.6 | GNAT 16.1.0 | Task105 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task105-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0 | Task105 replay of both GNAT campaigns | BROKER_REJECTED + independent-peer decoder / from evidence | FAIL | n/a |
| ada | ada-task106-default-14 | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 | Task106 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task106-default-16 | baseline e38f61d8 | 2.5+2.6 | GNAT 16.1.0 | Task106 original campaign | CLIENT_DECODER_REJECTED / from evidence | FAIL | n/a |
| ada | ada-task106-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0 | Task106 replay of both GNAT campaigns | BROKER_REJECTED + independent-peer decoder / from evidence | FAIL | n/a |
| ada | ada-task109-wss-default | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task109 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task109-wss-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task109 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task110-wss-default | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task110 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task110-wss-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task110 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task111-wss-default | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task111 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task111-wss-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task111 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task112-wss-default | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task112 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task112-wss-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task112 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task113-wss-default | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task113 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task113-wss-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task113 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task114-wss-default | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task114 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task114-wss-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task114 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task115-wss-default | baseline e38f61d8 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task115 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
| ada | ada-task115-wss-corrected | corrected-53393423 | 2.5+2.6 | GNAT 14.2.0 + 16.1.0; OpenSSL / mbedTLS 3.6.7 | Task115 GNAT 14/16 x OpenSSL/mbedTLS | by verified identity / from evidence | FAIL | n/a |
