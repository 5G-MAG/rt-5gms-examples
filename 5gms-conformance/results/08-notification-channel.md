# Feature 8: MQTT notification channel of the Media AF (real Mosquitto broker, Provider, Media AF, Media Session Handler client)

Written by `run.sh` from the real run of 2026-12-31 01:40:59 CET (19 s). Nothing in this file is typed in by hand.

## What was tested

| Item | Version |
|---|---|
| TS 26.510 | V19.2.0 (clauses 9.2.3.1, 10.2.1, 10.2.2, 10.2.3, 7.1.4.2, A.5.1) |
| TS 29.571 | V19.8.0 (DateTime, OpenAPI) |
| Media Application Provider | work/rev-prov 68183fa95296 |
| Media AF | d30c82c (the daemons are a copy of wt/fix-bind/build at d30c82c, made on 2026-12-31, with the service consumers at ae4fd0d; open5gs-mafd relinked with the mqtt option: libmosquitto 2.0.22, all other objects from the same build) |
| Media AS | work/rev-as2 fb3b30fcfa25 |
| Origin | work/rev-origin 0b7f82a7ba79 |
| conformance tests | work/integrate c281a6aca89e (uncommitted changes) |
| OpenResty | nginx version: openresty/1.31.9.1 |

## Steps

| Step | What the specification demands | Clauses | Checks | Result | Rows proven | Commit |
|---|---|---|---|---|---|---|
| 1 | The real broker is a trusted one for the notification channel: it speaks only TLS 1.3, and it authenticates every client by its token (no token and a wrong token are refused) | 10.2.1 of TS 26.510 | 5 of 5 | pass | `8dfe13fe3884` | c281a6aca89e |
| 2 | The Media AF uses the trusted broker with MQTT over TLS and its token, refuses a plain broker URL, and does not talk to a broker whose certificate it cannot trust | 10.2.1 of TS 26.510 | 5 of 5 | pass | `7e0138f13f12`, `8dfe13fe3884`, `4aa765098f33`, `2e2734f37af0` | c281a6aca89e |
| 3 | The Service Access Information at M5 carries the URL of the channel that the Media AF nominates | 10.2.1 and 9.2.3.1 of TS 26.510 | 4 of 4 | pass | `dc989126745c`, `2aa57dfeb16c`, `7e0138f13f12`, `4aa765098f33` | c281a6aca89e |
| 4 | A change of the Service Access Information is published to the common topic as a NotificationMessage in an MQTT PUBLISH with the Payload Format Indicator UTF-8, and a client that subscribed receives it | 10.2.1 to 10.2.3 of TS 26.510; 7.1.4.2 of TS 26.510 | 14 of 14 | pass | `eb53550b6e7c`, `8be71d0cbb7e`, `7e0138f13f12`, `8ae986de5f6c`, `cbd379fdb4f5`, `0c00758523ea`, `b967ae1c3bb9`, `4e09f5eb2fdf`, `aa47b70b9ce9`, `360c3e3e01c1`, `2455ce864317`, `0d61625750ee`, `a396eb4b49b5`, `9cb14aadd292`, `40d26a69c525`, `0bdddc81a9f4` | c281a6aca89e |

## Checks that failed

None.

## Rows

A row is proven when every check that names it passed in this run. Row ids, cards, levels and verdicts are those of the requirement packets and the verdict files of the audit (read only).

| Row | Card | Level | Audit verdict | Requirement (cut) | Step | Result | Commit |
|---|---|---|---|---|---|---|---|
| `8dfe13fe3884` | 122 | shall | implemented | The MQTT broker shall use appropriate client authentication mechanisms, such as a token-based authenticatio... | 1, 2 | pass | c281a6aca89e |
| `2e2734f37af0` | 210 | shall | implemented | The Media AF shall use a trusted MQTT broker for the exchange of these notifications. | 2 | pass | c281a6aca89e |
| `4aa765098f33` | 122 | shall | implemented | For this purpose, the MQTT protocol [50] shall be used over TLS as specified below.” *(the sentence before... | 2, 3 | pass | c281a6aca89e |
| `7e0138f13f12` | 210 | shall | implemented | The Media Session Handler and the Media AF shall support the usage of an MQTT notification channel that is... | 2, 3, 4 | pass | c281a6aca89e |
| `2aa57dfeb16c` | 210 | may | implemented | **notificationURL AbsoluteURL.** “Property name: notificationURL / Type: AbsoluteURL / Cardinality: 0..1 /... | 3 | pass | c281a6aca89e |
| `dc989126745c` | 210 | may | implemented | The Media AF instance may nominate an MQTT [50] endpoint URL in the notificationURL property of the Service... | 3 | pass | c281a6aca89e |
| `0bdddc81a9f4` | 210 | shall | implemented | **lastModified DateTime.** “Property name: lastModified / Type: DateTime / Cardinality: 0..1 / Description:... | 4 | pass | c281a6aca89e |
| `0c00758523ea` | 122 | shall | implemented | The MQTT Topics shall be structured as defined in clause 10.2.2. | 4 | pass | c281a6aca89e |
| `0d61625750ee` | 210 | shall | implemented | The reason for sending the notification message shall be indicated using one of the values in table 10.2.3-... | 4 | pass | c281a6aca89e |
| `2455ce864317` | 210 | shall | implemented | **type NotificationMessageType.** “Property name: type / Type: NotificationMessageType / Cardinality: 1..1... | 4 | pass | c281a6aca89e |
| `360c3e3e01c1` | 210 | shall | implemented | The type of the notification message shall be indicated using one of the values in table 10.2.3-2.” *(Table... | 4 | pass | c281a6aca89e |
| `40d26a69c525` | 210 | shall | implemented | **entityTag string.** “Property name: entityTag / Type: string / Cardinality: 0..1 / Description: Strong en... | 4 | pass | c281a6aca89e |
| `4e09f5eb2fdf` | 210 | shall | implemented | The notification message shall be conveyed in the Payload field which shall be a formatted as a Notificatio... | 4 | pass | c281a6aca89e |
| `8ae986de5f6c` | 122 | shall | implemented | The Media AF shall format each notification it publishes to the notification channel as an MQTT Application... | 4 | pass | c281a6aca89e |
| `8be71d0cbb7e` | 210 | describes | implemented | The Media AF shall notify the Media Session Handler about updates to the Service Access Information resourc... | 4 | pass | c281a6aca89e |
| `9cb14aadd292` | 210 | may | implemented | **serviceAccessInformation ServiceAccessInformation.** “Property name: serviceAccessInformation / Type: Ser... | 4 | pass | c281a6aca89e |
| `a396eb4b49b5` | 210 | shall | implemented | **reason NotificationReason.** “Property name: reason / Type: NotificationReason / Cardinality: 1..1 / Desc... | 4 | pass | c281a6aca89e |
| `aa47b70b9ce9` | 122 | shall | implemented | The MQTT Messages shall be formated according to clause 10.2.3. | 4 | pass | c281a6aca89e |
| `b967ae1c3bb9` | 122 | shall | implemented | Service Access Information update notification messages shall be published to the common topic.” *(the sent... | 4 | pass | c281a6aca89e |
| `cbd379fdb4f5` | 122 | shall | implemented | The Media AF shall format each notification it publishes to the notification channel as an MQTT Application... | 4 | pass | c281a6aca89e |
| `eb53550b6e7c` | 210 | shall | implemented | The Media AF shall format each notification it publishes to the notification channel as an MQTT Application... | 4 | pass | c281a6aca89e |

## Observations that no sentence of the pinned clauses demands

Implementation choices of the components and gaps of the specification that the run saw; they are neither a pass nor a failure.

- step publish, `m.count`: The subscriber received 1 notification(s) for the creation and 1 for the update of the Consumption Reporting Configuration (the Media AF publishes when the Service Access Information it would serve changes).
- step publish, `m.modified-format`: lastModified is typed DateTime (RFC 3339, whole seconds) and the Last-Modified header is an HTTP-date (RFC 9110, whole seconds); the two cannot be written the same, so the test compares the instants.

## What this test cannot prove here

- The broker authenticates a client by a password that is the token of the client. Mosquitto of this install has no JWT plugin, so the broker does not verify the signature, the expiry or the claims of a JSON Web Token: the clause names token-based authentication (JWT) as an example ("such as"), and the run shows that a client without the token and a client with a wrong token are refused and that the Media AF presents its token. That the broker verifies a JWT is not shown.
- Notifications for Dynamic Policy Instances and Network Assistance Sessions (the sub-topics {externalServiceId}/{resourceId}) and the Background Data Transfer cancellation need the 5G core (feature 2) and a Media Session Handler that created the resources; only the Service Access Information notification on the common topic is run here. The subscription of a client to a sub-topic is run to show that nothing of the Service Access Information update is published there.
- The Media Session Handler of the Android client is not run: the subscriber is an MQTT 5 client of this test (paho-mqtt) that connects with a user name and the token as the password. What the Android client does with the notificationURL, the broker address that it learns from the Service Access Information, is not shown.
- The Media AF process that the run starts is the product code of the build tree with the libmosquitto option switched on (README.md says how); a Media AF built without that option answers a configured notification channel with an error at start.
- Uplink, data collection, CMMF, RTC, eMBMS and 5MBS delivery are outside this feature.
