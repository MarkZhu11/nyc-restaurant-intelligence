# NYC restaurant inspection grading guide

Summary of the NYC Department of Health and Mental Hygiene (DOHMH) rules that the inspection
data follows. Source: NYC Health, "How We Score and Grade"
(https://www.nyc.gov/assets/doh/downloads/pdf/rii/how-we-score-grade.pdf) and the
Letter Grading for Restaurants page
(https://www.nyc.gov/site/doh/business/food-operators/letter-grading-for-restaurants.page).
Read the official pages for the binding rules; this page is a plain-language summary for the
analytics assistant.

## Points and letter grades

Inspectors add points for each violation they find. Lower scores are better.

| Score | Grade |
|---|---|
| 0–13 points | A |
| 14–27 points | B |
| 28 or more points | C |

## Violation categories and points

- **Public health hazard**: at least 7 points. Example: not keeping food at the right
  temperature.
- **Critical violation**: at least 5 points. Example: serving raw food such as a salad without
  washing it properly first.
- **General violation**: at least 2 points. Example: not properly sanitizing cooking utensils.

Points also rise with the condition level, from 1 (least extensive) to 5 (most extensive).
For example, one contaminated food item is a level 1 violation worth 7 points, and four or more
contaminated items is a level 4 violation worth 10 points.

## Initial inspection, re-inspection and the inspection cycle

A restaurant has two chances to earn an A in each inspection cycle.

- An **initial inspection** that scores in the A range is graded A.
- If the initial inspection does not score an A, the restaurant is scored but **not graded**.
  An inspector returns unannounced, typically within a month, for a **re-inspection**.
- The re-inspection is graded A, B or C.

In the open data, the initial inspection of a cycle is the "Cycle Inspection / Initial
Inspection" type and the return visit is "Cycle Inspection / Re-inspection". The risk score
uses routine initial inspections as its main input because re-inspections follow a failed
initial inspection and are not comparable.

## Grade Pending

If a re-inspection results in a B or C, the restaurant receives both the grade card and a
**Grade Pending** card. It may post either one until it has a hearing at the Office of
Administrative Trials and Hearings (OATH) Health Tribunal. In the data, grade `Z` is Grade
Pending, `P` is Grade Pending issued on re-opening after a closure, and `N` is Not Yet Graded
(see `docs/data_dictionary.md`).

## Monitoring inspections and closures

- Restaurants with very poor re-inspection results may get **monitoring inspections** about
  once a month until the score drops below 28 or the Department closes the restaurant.
- If a public health hazard cannot be corrected before the inspection ends, the Department
  may **close** the restaurant until it is fixed. It may also close a restaurant for serious
  and persistent violations. In the data this appears in the `action` field ("Establishment
  Closed by DOHMH", later "re-opened").

## What a grade does not say

A grade reflects the conditions found on the inspection day. It is not a certification that a
restaurant is safe or unsafe on another day, and this site's risk score is a triage ranking
built from past inspections, not a prediction of the next one.
