# Stage 10 Lineage Manual Review

- Snapshot: `20261104T160158Z`
- Source SHA-256: `8fcbf901a073697adc87fe4802f11537e12ec19f74962df92949c90baa09c493`
- Samples: 6 distinct real Restaurants
- Overall automated lineage result: PASS

每个样例均从 Raw CSV 的 1-based data-row number 出发，复核 Restaurant source-row count、Inspection candidate key/ID、Inspection source-row count，以及 violation code、canonical hash、duplicate count 和 clean Violation ID。

## 1. exact_duplicate — THE FAMOUS JIMBO'S HAMBURGER PALACE (`40390409`)

- Borough: `Manhattan`
- Inspection: `2026-02-10` / `Cycle Inspection / Initial Inspection`
- Inspection ID: `insp_a46646f31eed4e7a80c2bd998ce0ceb8`
- Status: `violations_cited`
- Restaurant lineage: Raw 17 = clean source_row_count 17
- Inspection lineage: Raw 10 = clean source_row_count 10
- Review verdict: PASS

| Raw row | Source hash | Violation code | Action |
|---:|---|---|---|
| 57297 | `8ce8e3f6a6f505d62998a48f5685933446b86267a253a5e0d5363c606f311b7c` | 09A | Violations were cited in the following area(s). |
| 59712 | `8ce8e3f6a6f505d62998a48f5685933446b86267a253a5e0d5363c606f311b7c` | 09A | Violations were cited in the following area(s). |
| 107202 | `02cecaa75f81a393b8cd6677c8df7d0b7c5fcd3293082ff9abb4dcc58e5f64a5` | 02G | Violations were cited in the following area(s). |
| 109310 | `02cecaa75f81a393b8cd6677c8df7d0b7c5fcd3293082ff9abb4dcc58e5f64a5` | 02G | Violations were cited in the following area(s). |
| 178651 | `edd7aa8107fa0612df0643227dbd0d5928b2545ce0d5dda2114e8470eb227cda` | 06B | Violations were cited in the following area(s). |
| 183045 | `edd7aa8107fa0612df0643227dbd0d5928b2545ce0d5dda2114e8470eb227cda` | 06B | Violations were cited in the following area(s). |
| 229877 | `adbe1746be533df29ab0a5a0cb864ab28bb75138cc2496677a1bb39b520cb0fb` | 10G | Violations were cited in the following area(s). |
| 233257 | `adbe1746be533df29ab0a5a0cb864ab28bb75138cc2496677a1bb39b520cb0fb` | 10G | Violations were cited in the following area(s). |
| 288839 | `bbf6514d23f68df92af85bb40a319b553a92612d11466f567c8e8f44e488fd07` | 10F | Violations were cited in the following area(s). |
| 293464 | `bbf6514d23f68df92af85bb40a319b553a92612d11466f567c8e8f44e488fd07` | 10F | Violations were cited in the following area(s). |

| Clean violation ID | Code | Source rows | Canonical source hash | Duplicate |
|---|---|---:|---|---|
| `viol_d91c79df5a974f4915ace796f15f6fbe` | `02G` | 2 | `02cecaa75f81a393b8cd6677c8df7d0b7c5fcd3293082ff9abb4dcc58e5f64a5` | True |
| `viol_95b087d021f54f136869244af4850833` | `06B` | 2 | `edd7aa8107fa0612df0643227dbd0d5928b2545ce0d5dda2114e8470eb227cda` | True |
| `viol_3630fb43d9c8a7ac314a00f251dd1d61` | `09A` | 2 | `8ce8e3f6a6f505d62998a48f5685933446b86267a253a5e0d5363c606f311b7c` | True |
| `viol_024cdee83e810719ff9c1a603e95102e` | `10F` | 2 | `bbf6514d23f68df92af85bb40a319b553a92612d11466f567c8e8f44e488fd07` | True |
| `viol_98e407dbf8f968618a568179494cdd41` | `10G` | 2 | `adbe1746be533df29ab0a5a0cb864ab28bb75138cc2496677a1bb39b520cb0fb` | True |

Checks: `restaurant_source_count_matches`=PASS, `inspection_id_matches_candidate_key`=PASS, `inspection_source_count_matches`=PASS, `source_row_numbers_are_unique`=PASS, `violation_mapping_matches`=PASS

## 2. no_violations — PATSY'S ITALIAN RESTAURANT (`40365789`)

- Borough: `Manhattan`
- Inspection: `2025-08-12` / `Cycle Inspection / Initial Inspection`
- Inspection ID: `insp_f952ce59b5fe9126e28a1425f7b36740`
- Status: `no_violations`
- Restaurant lineage: Raw 14 = clean source_row_count 14
- Inspection lineage: Raw 1 = clean source_row_count 1
- Review verdict: PASS

| Raw row | Source hash | Violation code | Action |
|---:|---|---|---|
| 194124 | `28870e9a01cff641f9ad7c0d8fb5af977b2ba8cc3e748c2e36305c5eae7a952f` | `<NULL>` | No violations were recorded at the time of this inspection. |

| Clean violation ID | Code | Source rows | Canonical source hash | Duplicate |
|---|---|---:|---|---|
| — | — | 0 | — | false |

Checks: `restaurant_source_count_matches`=PASS, `inspection_id_matches_candidate_key`=PASS, `inspection_source_count_matches`=PASS, `source_row_numbers_are_unique`=PASS, `violation_mapping_matches`=PASS

## 3. cited_missing_code — THE SOUL SPOT (`40962335`)

- Borough: `Brooklyn`
- Inspection: `2025-10-05` / `Inter-Agency Task Force / Initial Inspection`
- Inspection ID: `insp_3c5be69c723e792a060e7111476c3f98`
- Status: `cited_missing_code`
- Restaurant lineage: Raw 20 = clean source_row_count 20
- Inspection lineage: Raw 1 = clean source_row_count 1
- Review verdict: PASS

| Raw row | Source hash | Violation code | Action |
|---:|---|---|---|
| 92321 | `4e212d1a0d72a74af1aea9b4f4d3d0c923c547c6376e3027b5e8e55279ef96a6` | `<NULL>` | Violations were cited in the following area(s). |

| Clean violation ID | Code | Source rows | Canonical source hash | Duplicate |
|---|---|---:|---|---|
| — | — | 0 | — | false |

Checks: `restaurant_source_count_matches`=PASS, `inspection_id_matches_candidate_key`=PASS, `inspection_source_count_matches`=PASS, `source_row_numbers_are_unique`=PASS, `violation_mapping_matches`=PASS

## 4. reopened — REBEN LUNCHEONETTE (`40365546`)

- Borough: `Brooklyn`
- Inspection: `2024-03-05` / `Cycle Inspection / Reopening Inspection`
- Inspection ID: `insp_a87a7b6f0add04e20d3f7176d999ac3e`
- Status: `reopened`
- Restaurant lineage: Raw 28 = clean source_row_count 28
- Inspection lineage: Raw 1 = clean source_row_count 1
- Review verdict: PASS

| Raw row | Source hash | Violation code | Action |
|---:|---|---|---|
| 6227 | `603599b1f8333c567c9056f97fd96bbe90a1a250019283a30bef5a072353f5ae` | 10F | Establishment re-opened by DOHMH. |

| Clean violation ID | Code | Source rows | Canonical source hash | Duplicate |
|---|---|---:|---|---|
| `viol_313232505e42bba7577b29e4677d981e` | `10F` | 1 | `603599b1f8333c567c9056f97fd96bbe90a1a250019283a30bef5a072353f5ae` | False |

Checks: `restaurant_source_count_matches`=PASS, `inspection_id_matches_candidate_key`=PASS, `inspection_source_count_matches`=PASS, `source_row_numbers_are_unique`=PASS, `violation_mapping_matches`=PASS

## 5. closed — NANCY'S RESTAURANT (`40365938`)

- Borough: `Queens`
- Inspection: `2023-01-12` / `Cycle Inspection / Initial Inspection`
- Inspection ID: `insp_7fed9da5f537ffde605700efb2d3df17`
- Status: `closed`
- Restaurant lineage: Raw 15 = clean source_row_count 15
- Inspection lineage: Raw 9 = clean source_row_count 9
- Review verdict: PASS

| Raw row | Source hash | Violation code | Action |
|---:|---|---|---|
| 6969 | `e1f5aaa0ce6309f26bd9a24c25b12e65c7c9f8bdc12b2270fea5553b235db7dc` | 04M | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. |
| 10085 | `44a0da7293b0e2718cebc02748c9f65ba1d287304341195c2de6dc65cbc5248f` | 04H | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. |
| 73367 | `8250b566ef9c3d1668d14afa98f532e9e903b6f59c30db910c4502e2e11e5c64` | 08A | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. |
| 89610 | `f20fadc1dc67974769754107bbc03e18ed17e8646de88cb834aaa1d575cc9b8b` | 10F | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. |
| 195475 | `43f7ab442068a5a4573dde1d3bc3ecc37e19bf36d6c3f2bdd62552a0dff38873` | 08C | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. |
| 198907 | `44c2f0763be5e1706920d195c434ba88064e49dc9fd06cd262f453f1428236fa` | 04L | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. |
| 218910 | `b9186961cd671f1411e076b96a8a13ed43922fa79796a5562d43be1d3955dd8d` | 10B | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. |
| 256585 | `6362f793eb10fe20dac47de3d9a8856d5f4431a7b91e1d1dfb0ed8557073b224` | 06D | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. |
| 282514 | `61fd6d89a4c4bb5f2cf9e62e1fbeb2d595ed980cc3a0206232d12d130ed07fd7` | 02H | Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed. |

| Clean violation ID | Code | Source rows | Canonical source hash | Duplicate |
|---|---|---:|---|---|
| `viol_42fa1da0c856c5063ac61e7e20dabc9e` | `02H` | 1 | `61fd6d89a4c4bb5f2cf9e62e1fbeb2d595ed980cc3a0206232d12d130ed07fd7` | False |
| `viol_fd7bf9d8dbc523b76037236d278fe424` | `04H` | 1 | `44a0da7293b0e2718cebc02748c9f65ba1d287304341195c2de6dc65cbc5248f` | False |
| `viol_57a17677f64c3dd317a2b2633d6e82ef` | `04L` | 1 | `44c2f0763be5e1706920d195c434ba88064e49dc9fd06cd262f453f1428236fa` | False |
| `viol_e4dcae7173fee76e1c9a968f5dfe3c3f` | `04M` | 1 | `e1f5aaa0ce6309f26bd9a24c25b12e65c7c9f8bdc12b2270fea5553b235db7dc` | False |
| `viol_e4c4ad003c6913a35294ede5c334c490` | `06D` | 1 | `6362f793eb10fe20dac47de3d9a8856d5f4431a7b91e1d1dfb0ed8557073b224` | False |
| `viol_4e4a19df46c3d554235ef0e94b611afe` | `08A` | 1 | `8250b566ef9c3d1668d14afa98f532e9e903b6f59c30db910c4502e2e11e5c64` | False |
| `viol_1495e0e1dc783da2cb19bbb2728646c2` | `08C` | 1 | `43f7ab442068a5a4573dde1d3bc3ecc37e19bf36d6c3f2bdd62552a0dff38873` | False |
| `viol_76ed8001a74dc9ed09dff9e8942d40f6` | `10B` | 1 | `b9186961cd671f1411e076b96a8a13ed43922fa79796a5562d43be1d3955dd8d` | False |
| `viol_e525490f262bb08140ff537b47bce524` | `10F` | 1 | `f20fadc1dc67974769754107bbc03e18ed17e8646de88cb834aaa1d575cc9b8b` | False |

Checks: `restaurant_source_count_matches`=PASS, `inspection_id_matches_candidate_key`=PASS, `inspection_source_count_matches`=PASS, `source_row_numbers_are_unique`=PASS, `violation_mapping_matches`=PASS

## 6. multi_violation — MORRIS PARK BAKE SHOP (`30075445`)

- Borough: `Bronx`
- Inspection: `2023-08-01` / `Cycle Inspection / Initial Inspection`
- Inspection ID: `insp_82c165f5543cd2782a2215301d68cb77`
- Status: `violations_cited`
- Restaurant lineage: Raw 11 = clean source_row_count 11
- Inspection lineage: Raw 3 = clean source_row_count 3
- Review verdict: PASS

| Raw row | Source hash | Violation code | Action |
|---:|---|---|---|
| 180499 | `da66fb559a8550dffed10638b4fd91619b451e39c683aabc8a76f77c2462492b` | 08A | Violations were cited in the following area(s). |
| 198782 | `2b668a3e796d4f2af5e776d42cbcf25957e3e2c3407f982ac181794d63558a98` | 04L | Violations were cited in the following area(s). |
| 211191 | `59703a212848bcb9f329e4c1b442e89d9c3e66dc0262a01e947abdd7a349f4a2` | 05H | Violations were cited in the following area(s). |

| Clean violation ID | Code | Source rows | Canonical source hash | Duplicate |
|---|---|---:|---|---|
| `viol_9211f15844b33654b2af83d81487ab30` | `04L` | 1 | `2b668a3e796d4f2af5e776d42cbcf25957e3e2c3407f982ac181794d63558a98` | False |
| `viol_96fde53c4e2e3746bfffad49e7a8a6ca` | `05H` | 1 | `59703a212848bcb9f329e4c1b442e89d9c3e66dc0262a01e947abdd7a349f4a2` | False |
| `viol_7b7ad7d61abcd193b37757c6db82d5ac` | `08A` | 1 | `da66fb559a8550dffed10638b4fd91619b451e39c683aabc8a76f77c2462492b` | False |

Checks: `restaurant_source_count_matches`=PASS, `inspection_id_matches_candidate_key`=PASS, `inspection_source_count_matches`=PASS, `source_row_numbers_are_unique`=PASS, `violation_mapping_matches`=PASS
