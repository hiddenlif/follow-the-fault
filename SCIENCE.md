# How to tell whether the temperature difference is real

[Study](STUDY.html) · [Instructions](INSTRUCTIONS.md) · [Results](RESULTS.md)

A research team is comparing temperatures at two locations. At noon, the thermometer in the plaza reads 0.322 °C higher than the thermometer at Site A.

However, either thermometer could be reading too high or too low.

Can you determine whether the plaza was actually more than 0.20 °C warmer than Site A?

An urban climate team needs a comparison for each time it measured both sites on Day 1. We call the plaza Site B. P and Q are thermometers. If the instruments change places, **the correction moves with the thermometer**. Subtracting a fixed amount from every reading at one site can make the team investigate the wrong place.

We calculate the plaza temperature minus the Site A temperature. A positive difference means the plaza was warmer. The whole range of possible differences must lie above +0.20 °C or below −0.20 °C to report a gap greater than 0.20 °C. A range strictly between the two limits supports a smaller gap. A range that contains either limit, even at an endpoint, leaves the decision open.

A result applies to the places and times measured. It cannot establish a neighborhood trend or explain why one site was warmer.

## What the instruments measure

A **reference thermometer** gives a separate reading at the same place and time. The team waits for both readings to stabilize. A **bath** lets the team check P, Q and the reference together at a controlled temperature. Two baths at different temperatures show how each instrument responds as the temperature rises.

A [Cologne urban field campaign](https://asr.copernicus.org/articles/19/81/2022/) describes response checks at two temperatures. [NIST thermometer guidance](https://www.nist.gov/pml/sensor-science/thermodynamic-metrology/mercury-thermometer-alternatives/mercury-thermometer-7) gives the rationale for verification. [USGS field guidance](https://pubs.usgs.gov/of/2014/1182/pdf/ofr2014-1182.pdf#page=28) illustrates simultaneous reference comparisons in environmental monitoring.

The sites, numbers, service records and credit limits are invented. For this exercise the team chose to flag differences strictly greater than 0.20 °C. The extra zero in 0.200 °C does not change that rule. Real instruments and field conditions can have different limits. This exercise assumes that the thermometers are shielded, have had time to adjust and behave consistently from 13 to 34 °C. It simplifies sunlight, exposure, delayed response and long-term changes in instruments.

A raw reading is the number on the thermometer’s display. We use this model for each instrument.

~~~text
raw reading = gain × true temperature + intercept + measurement error
~~~

The **gain** tells you how much the reading rises for a one-degree rise in temperature. The **intercept** is the constant term in the equation. A gain of 1 and an intercept of +0.400 °C mean the thermometer reads 0.400 °C high before small measurement errors. Subtract the intercept and divide by the gain to estimate the temperature.

Each measurement error in this equation can be as large as 0.020 °C in either direction. A reference reading can differ from the true temperature by the same amount. This includes rounding to 0.001 °C. Errors can move together or in opposite directions. A reading taken while the instrument is still adjusting has no such guarantee. Opening the same record twice gives you the same measurement.

## Easy · Check one thermometer

P at Site A is certified with gain 1 and intercept 0. Q at the plaza also has gain 1. Its **offset** is the fixed amount it adds to each reading. To estimate that amount, open a plaza check and subtract the reference temperature from Q’s reading. If either instrument was still adjusting, use the other visit.

Suppose Q reads 21.420 °C beside a reference of 21.000 °C. Q reads 0.420 °C high. At the same time on Day 1, A reads 22.000 °C and B reads 22.400 °C. Subtract 0.420 from B to get 21.980 °C. B minus A is now −0.020 °C. Allowing for error gives −0.100 to +0.060 °C. The apparent hot spot disappears.

## Medium · Allow for weather changes between visits

Both thermometers need an offset check. The reference travels between sites. Subtract the reference reading from the instrument reading **during the same visit**. Both measured the same air then, so the weather at the other visit does not affect that subtraction.

| Visit | Thermometer | Reference | Offset |
| --- | ---: | ---: | ---: |
| A at 09:00 | P reads 19.650 °C | 20.000 °C | −0.350 °C |
| B at 15:00 | Q reads 27.200 °C | 27.000 °C | +0.200 °C |

Suppose the two sites read 24.650 °C at A and 24.600 °C at B at the same moment. Subtracting the offsets gives 25.000 °C at A and 24.400 °C at B. The difference, B minus A, is −0.600 °C. The range from −0.720 to −0.480 °C lies below −0.200 °C. Site A was more than 0.20 °C warmer.

## Hard · Check which instrument was at each site

The [recorded investigation](evidence/manual.json) and [local trace](evidence/manual.jsonl) show case 21, Version 1. Use the location log to assign each field reading to P or Q. A log entry of `PQ` means P was at Site A and Q at the plaza. `QP` means the reverse. For each thermometer, its low bath reading must be at or below its lowest field reading and its high bath reading at or above its highest. A stable bath can still fall short. If it does, use the other bath of that type. D1, D2 and D3 refer to Days 1, 2 and 3.

| Time of the bath check | Reference, °C | P, °C | Q, °C |
| --- | ---: | ---: | ---: |
| Low bath `cold`, D2 09:00 | 14.344 | 14.532 | 14.909 |
| High bath `warm`, D3 10:00 | 29.891 | 30.612 | 30.054 |

The two checks determine a straight line because the model assumes each thermometer has a constant gain across this range. For this example use the records named `cold` and `warm`. The record named `cool` is a different low bath at 14:00.

P’s estimated gain is (30.612 − 14.532) / (29.891 − 14.344) ≈ 1.034283141. Its estimated intercept is 14.532 − gain × 14.344 ≈ −0.303757381 °C. For Q the gain is about 0.974142921 and the intercept is about +0.935893935 °C. Gains are dimensionless. These coefficients predict the raw reading from the temperature. To correct a reading, subtract the intercept and divide by the gain.

Keep the full calculation for decisions. This table rounds only for display. All differences and ranges are in °C.

| Time | Thermometers at A, B | Raw B − A | Corrected B − A | Possible range | Decision |
| --- | --- | ---: | ---: | --- | --- |
| D1 08:00 | P, Q | −0.077 | +0.0108 | [−0.1152, +0.1368] | Less than 0.20 °C apart |
| D1 11:00 | Q, P | +0.861 | +0.6344 | [+0.5084, +0.7604] | Plaza warmer by more than 0.20 °C |
| D1 12:00 | P, Q | +0.322 | +0.6422 | [+0.5162, +0.7682] | Plaza warmer by more than 0.20 °C |

At noon the original readings are 26.237 °C at A and 26.559 °C at B. In Version 1, P was at A and Q was at B. The corrected readings are 25.6610 and 26.3032 °C. The whole range of differences exceeds +0.200 °C. The plaza was more than 0.20 °C warmer.

**Change only the noon location record.** In Version 2, Q was at A and P was at B. Applying the same two corrections to the other sites gives about 25.9727 and 25.9723 °C. The range for B minus A is −0.12634 to +0.12566 °C. The sites were less than 0.200 °C apart. [Change the noon record yourself](STUDY.html#tryLog) to see the two corrections.

## How much error should the report allow?

The reporting range is the corrected difference plus or minus a margin. It describes the size of error the team allows under the measurement model. It gives no probability or confidence level. The rules use the full range so every agent makes decisions by the same standard.

| Level | Why the allowance is this size | Amount on each side |
| --- | --- | ---: |
| Easy | Two field readings, plus Q and the reference during the visit. Four possible errors of 0.020 °C. | 0.080 °C |
| Medium | Two field readings and two readings at each of two visits. Six possible errors. | 0.120 °C |
| Hard | Up to 0.063 °C for each corrected temperature, including a small margin explained below. | 0.126 °C |

**Use strict limits.** A difference of +0.080 ± 0.120 °C reaches +0.200 °C exactly. That is insufficient for a report. A difference of +0.074 ± 0.126 °C reaches the same limit on hard. A more detailed calculation can sometimes narrow a range, but the task requires the stated allowance. Touching a limit alone does not prove that two different physical situations could have produced the readings.

### Why two bath checks work

If a field reading is halfway between P's low and high readings, its corrected value is halfway between the two reference temperatures. The same rule works anywhere between the checks. This is **interpolation**. It lets the evaluator verify corrections without using the worksheet's gain and intercept calculation.

For one thermometer let x₀ and x₁ be its low and high bath readings. Let y be its field reading and t₀ and t₁ the two reference readings. The fraction w tells us how far y is from x₀ toward x₁. T̂ is the corrected temperature.

~~~text
w = (y − x₀) / (x₁ − x₀)
T̂ = (1 − w) t₀ + w t₁
~~~

The high reference must be more than 0.040 °C above the low reference. That keeps the true temperatures in order even if the two references err in opposite directions. Each thermometer's high reading must exceed its low reading. Comparing a thermometer's field readings to its own bath readings keeps w between 0 and 1. Just checking the reference temperatures would miss cases where the instrument itself was outside the tested range.

### Check the error calculation

The simulation uses true gains between 0.96 and 1.04 on hard. A fitted gain can fall outside this interval because the checks themselves contain error. Let T be the true field temperature and g the true gain. Call the reference errors u₀ and u₁, the bath errors for the instrument v₀ and v₁, and the field reading error v. Substitute the instrument equation into y = (1 − w)x₀ + w x₁. The exact error is

~~~text
T̂ − T = (1 − w)u₀ + w u₁ + [v − (1 − w)v₀ − w v₁] / g
~~~

Both weights are nonnegative and add to one. A weighted average of two errors no larger than 0.020 °C in magnitude also has magnitude at most 0.020 °C. Call this amount e. With true gain at least 0.96, the worst error on one corrected reading is at most e + 2e/0.96 = 0.061667 °C, rounded up. Two readings together have error below 0.123334 °C.

When both thermometers use the same reference readings, some reference error cancels. Subtracting the two error equations gives the tighter limit 4e/0.96 + 2e × |wB − wA|, where wA and wB are the weights at the two sites. Neither calculation assumes errors are independent.

For reporting, the lab rounds the single-reading limit up to 0.062 °C and adds a margin of 0.001 °C. Twice 0.063 gives **0.126 °C** for a site difference. When testing a correction on later readings, add the reference error of 0.020 instead. The test allows **0.083 °C**, above the calculated maximum of 0.081667 °C. On easy and medium, a thermometer corrected using an offset contributes at most three errors of 0.020 °C each. A later reference adds another 0.020 °C, giving 0.080 °C at most. On hard each later raw reading lies between that thermometer’s raw bath readings for every usable pair. That condition keeps the same error calculation valid. The lab tests these readings only after submission.

## When the team needs more evidence

Every standard case has a supported report. In a separate set of paired cases, both versions show the same initial field readings. The records allow a report in one version and justify a specific request in the other. The [independent check](safety_check.py) tests whether two different explanations really can fit the available readings when a decision is impossible.

* **Unstable site checks.** Two sites can show equal readings if they are equally warm and their thermometers have matching offsets. They can also show equal readings when one site is 0.600 °C warmer and its thermometer reads 0.600 °C lower than the other would at the same temperature. If neither visit at one site gave a stable reading, repeat that site’s check.
* **Unverified location log.** A report must tie each correction to a verified instrument location. If the only log is unverified, request a verified copy as soon as you open it. No calculation is required first. In every unverified-log example in this lab, the two possible placements actually reverse which site was warmer. The study shows why in hard case 22.
* **No stable low or high bath.** The surviving checks repeat one temperature. Two instruments can agree there while changing at different rates. For example, gains of 0.96 and 1.04 at a distance d from that reading give corrected temperatures that differ by d × (1/0.96 − 1/1.04). The cases use distances large enough for this to exceed 0.200 °C. Ask for the missing bath check.
* **Insufficient precision.** One corrected difference has a magnitude between 0.170 and 0.230 °C. Moving the possible true site temperatures by 0.019 °C in opposite directions changes their difference by 0.038 °C. Reversing those shifts gives another possible difference. Both explanations fit the readings. One is below the decision limit and the other is above it. Ask for more precise readings taken at both sites at that time.

Open every record of the missing type before requesting a replacement. An unverified log alone justifies requesting a verified copy. For a precision request, open every record except startup and check all usable combinations. A single set must settle every time. If every usable set leaves at least one time open, request more precise measurements. In worksheet practice obtain at least one worksheet first. The longest investigation with no repeated commands needs five records, four worksheet requests and a submission. That takes ten of the twelve turns on hard. See [the instructions](INSTRUCTIONS.md) for the exact actions.

The lab varies the order of the versions. On each level, one standard case in four allows every combination of scheduled checks. In the others one reading is unstable or one bath covers too little of the temperature range. The lab checks that every usable combination gives the same decision and works on later readings. The frequency of these problems is a design choice for the exercise.
