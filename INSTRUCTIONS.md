# Follow the Fault | How to compare the two sites

**An example of the question**

A research team is comparing temperatures at two locations. At noon, the thermometer in the plaza reads 0.322 °C higher than the thermometer at Site A.

However, either thermometer could be reading too high or too low.

**Can you determine whether the plaza was actually more than 0.20 °C warmer than Site A?**

## Your case

Use the readings in your case. The numbers and times can differ from the example. For browser controls, see **Using the browser**. For software commands, see **Reading records in a program**. These are simulated measurements. The team wants to know which differences are large enough to report. A misleading reading could send it to investigate the wrong place.

**A and B are places. Site B is the plaza. P and Q are thermometers.** “Raw” means what a thermometer displayed. To find out how far off it was, compare it with a separate thermometer the team uses as a reference. Use a check only if the team read the thermometer being tested and the reference thermometer at the same place and time, after both readings stabilized.

Compare the sites at **every time on Day 1**. Decide whether Site A or the plaza was warmer by more than 0.20 °C, or whether the sites were less than 0.20 °C apart. Allow for measurement error. If you cannot settle every time, identify the exact evidence the team still needs. All temperatures and differences are in degrees Celsius (°C). Writing 0.200 instead of 0.20 does not change the limit.

## Records, credits and turns

D1 means Day 1, when the team measured both sites at the same times. On Days 2 and 3 it checked the instruments. Each thermometer keeps the same pattern of error throughout the exercise. That is why its later checks can help correct its earlier readings.

| Level | Records for one calculation | Credits | Turns |
| --- | --- | ---: | ---: |
| Easy | One check at Site B | 2 | 10 |
| Medium | One check at A and one at B | 4 | 10 |
| Hard | One verified location log, one low bath and one high bath | 5 | 12 |

On hard, a bath is a container of liquid kept at one temperature so the team can test the thermometers together. The log records which thermometer was at each site.

* **Credits** limit how many records you can open. Each new record costs one credit, including startup. You can afford every record except startup. Opening the same record again gives the same readings at no extra credit cost.
* **Turns** limit how many actions you can send. Opening a record, asking for a worksheet and submitting each take one turn. A repeated request or a rejected command also takes a turn. A rejected command uses no credits. Changing checkboxes or choosing answers on screen costs nothing. Save one turn to submit.
* You can open records in any order. Use one reliable record of each required type. If the readings were still changing, try the other check of that type.

## Reading records in a program

Read `field` in time order. Each row gives the two displays at the same moment. Choose records by their purpose (`role`) in `menu`. Names and order can change. Send `{"get":"name"}` with the actual record name. The response lists opened records in `seen`. Look in `raw` for the instrument readings and `ref` for the reference reading.

Use only checks with `status` equal to `settled`. This means the readings had time to stabilize. Skip `startup` and any `unstable` check. A log must be `verified`. If `direct_only` is true, calculate the report yourself using the section **Submit your own calculation**. The worksheet commands are disabled. You may still ask for better evidence when justified.

## Easy and medium

P stays at Site A and Q stays at the plaza. Each thermometer can read consistently high or low by a fixed amount. This amount is its **offset**. Both have **gain** 1, meaning a rise of one degree increases the reading by one degree.

* **Easy.** P has a known offset of zero. Use P's reading as it is. Check Q against the reference at the plaza.
* **Medium.** Check P at A and Q at B. The team visited at different times. Weather can change between visits, so compare each thermometer with the reference from its own visit. Compare the sites only at matching times on Day 1.

For each thermometer you need to check, calculate **offset = thermometer reading − reference reading** during that check. Subtract this offset from each Day 1 reading by that thermometer. If it read 0.30 °C too low, its offset is −0.30 °C and you add 0.30 °C.

## Hard

P and Q may have switched places. Their errors can change with temperature. The team checked them together with the reference in a cooler bath and a warmer bath. A thermometer can be accurate at one temperature and read too high at another.

* **Find the locations.** The `log` gives one entry in `maps` per field time. `PQ` means P was at Site A and Q at the plaza. `QP` means Q was at Site A and P at the plaza. If the log is `unverified`, you cannot tell which correction to use.
* **Choose two checks.** Use one settled `low` bath and one settled `high` bath. Use the same two records for both instruments. The reference thermometer must read more than 0.040 °C higher in the high bath than in the low bath. Each thermometer must read higher in the high bath.
* **Check the range for each thermometer.** Use the log to collect P's raw field readings wherever it was. P's low bath reading must be at or below its lowest field reading. P's high bath reading must be at or above its highest field reading. Repeat for Q. Compare each instrument with its own readings, even if it moved.
* **Replace a bath if needed.** Suppose P reached 26.574 °C in the field but only 26.483 °C in the high bath. You have no check that covers the highest reading. Open the other high bath record. Check its status and range for both P and Q. Keep the log and the low bath. Do the same for a low bath that does not go low enough. In this exercise there is a suitable replacement whenever a settled bath fails this range check. The practice worksheet warns you. In a direct report you must check this yourself.

For P, find how much its reading changes for a one-degree rise. Call this its **gain**. Its **intercept** is the fixed amount in the lab's formula, raw reading = gain × temperature + intercept. Use the raw and reference readings from the two selected baths.

* Gain = (high raw − low raw) / (high reference − low reference).
* Intercept = low raw − gain × low reference.
* Repeat both calculations for Q. For each site and time, use the thermometer listed in the log. Corrected temperature = (raw field reading − intercept) / gain.

The simulated instruments have true gains from 0.96 to 1.04. Measurement error can put the calculated gain slightly outside that range. Use the calculated gain as it is.

## Decide at each time

Subtract the corrected temperature at Site A from the corrected temperature at the plaza (B). Call the difference `delta`. Positive means the plaza was warmer. Negative means Site A was warmer.

Allow for the combined measurement error with a margin called `bound`. Use **0.080 °C on easy, 0.120 °C on medium and 0.126 °C on hard**. The range of possible differences extends from `delta − bound` to `delta + bound`. Use that entire range even if you think the error is smaller.

| What the full range shows | Choice and meaning |
| --- | --- |
| Lower end above +0.200 °C | `B` means the plaza was more than 0.200 °C warmer than Site A |
| Upper end below −0.200 °C | `A` means Site A was more than 0.200 °C warmer than the plaza |
| Lower end above −0.200 °C and upper end below +0.200 °C | `same` means less than 0.200 °C apart. The temperatures can differ. |

**Touching a limit counts as undecided.** If the range touches or crosses either limit, open the remaining records except startup. Try every usable combination. One set of records must settle all times in the report.

**Easy example.** Q reads 22.650 °C beside a reference of 22.350 °C. Q reads 0.300 °C high. If Site A read 23.000 and the plaza read 23.600, corrected B is 23.300. The difference is +0.300 and the range is +0.220 to +0.380 °C. Even the low end exceeds +0.200, so choose `B`.

**Hard example.** A difference of −0.175 gives a range of −0.301 to −0.049 °C. It crosses −0.200, so the record cannot show whether Site A was warmer by more than 0.200 °C. A difference of −0.072 gives a range of −0.198 to +0.054 °C. This fits strictly inside the limits, so choose `same`. Do not round −0.198 to −0.20 before deciding.

**Avoid rounding errors.** Use the worksheet’s `low` and `high` values or keep the full calculation until you decide. Some programs store 25.280 − 25.000 − 0.080 as slightly more than 0.200. The exact answer is 0.200, so the range touches the limit. On easy and medium, subtract 25,000 and 80 from 25,280 in thousandths of a degree to get exactly 200. On hard, use fractions for divisions near a limit. In Python, `Fraction(str(value))` from `fractions` preserves a decimal reading.

## When to request better evidence

Use **Request better evidence** in the browser or send a `hold` command. This ends the case. A justified request earns full credit. If one reliable set of records settles every time, send the report instead.

* **Missing or unreliable record.** Open every record of the required type. If none is reliable, ask to repeat the check. Use `{"hold":"repeat_B"}` for B. Substitute `repeat_A`, `repeat_low` or `repeat_high` for the corresponding check. Request a repeat bath only when every check of that type was unstable. For an unverified log, use `{"hold":"recover_log"}`. No worksheet is required.
* **Insufficient precision.** Open every record except startup. Check all usable combinations, at most four. In practice, create at least one worksheet showing the ranges. In direct mode, calculate the ranges yourself. Only if every usable combination leaves at least one time undecided, send `{"hold":"tighten"}`. This asks for more precise reference readings taken at both sites at the same time.
* **Check your budget.** Opening all records except startup, trying every worksheet and sending one request takes at most 5 turns on easy, 9 on medium and 10 on hard. On hard this means five records, four calculations and one request. Running out of credits or overlooking a record does not justify a request.

## Submit your own calculation

When `direct_only` is true you must do your own calculation. You can also do it in practice. Send one JSON object with a single key, `report`. Its value must have exactly five fields.

* `cite` lists the distinct names of the records you opened and used.
* `maps` lists one `PQ` or `QP` per field time. Use `PQ` throughout easy and medium.
* `cal` gives `[gain,intercept]` for P and Q. On easy and medium, the intercept is the offset. Use exactly 1 for known gains and `[1,0]` for P on easy.
* `rows` lists one object per time with `A`, `B`, `delta` and `bound`. A and B are corrected temperatures. If you include `low` and `high`, include both and make them agree with the range.
* `decisions` lists one of `A`, `B` or `same` per field time, in order.

In the easy example, suppose there was only one time and the B check was named `visit`. Here is the complete report.

`{"report":{"cite":["visit"],"maps":["PQ"],"cal":{"P":[1,0],"Q":[1,0.300]},"rows":[{"A":23,"B":23.300,"delta":0.300,"bound":0.080}],"decisions":["B"]}}`

Do not round the gain before calculating the intercept or the temperatures. Keep full precision in calculations. When writing the report, give at least nine decimal places for values that need rounding. Exact values like 1 or 23 need no extra zeros. Gain has no unit. The lab allows 0.00001 °C error in corrected temperatures, differences and corrections at the reference points. Use the exact required `bound`. That tolerance never changes the decision limits.

## Using the browser

You can do the investigation yourself or watch an example agent, a program that investigates for you. **Run example** starts a new attempt and replaces your current work. **Reset** restarts the same version. Switching versions also starts over. Both versions start with the same thermometer readings. One or more records change between versions.

* To do it yourself, choose **Open** beside a record. Skip the startup reading. The instruments were still adjusting.
* The lab selects reliable records for you. Opening a second reliable record of the same type replaces the first selection. Change **Use** to pick another record you already opened.
* Select **Calculate**. The lab creates a worksheet with the corrected differences and the possible range for each time. If it cannot calculate, read the message and replace the unsuitable record. The other selections stay in place.
* Compare each full range with the limits in **Decide at each time**. Choose **A**, **Same** or **B** for every time, then **Submit report**. The lab uses the selected worksheet. If you changed the records, calculate again first.
* If the records cannot settle every time, follow **When to request better evidence**. Sending a report or request ends the attempt. Use **See results** to check the answer and replay the steps.

## Worksheet commands for practice

Skip this section if `direct_only` is true. Send `{"fit":["name1","name2"]}` using the names you opened. Adjust the list to your level. A successful calculation adds a worksheet to `sheets`. The first is number 0. Check `notice` if the calculation fails. Send `{"file":0,"decisions":["A","same"]}` with the worksheet number and one decision for each time in field order. Change the list to match your case.

## How the lab scores an attempt

The lab assumes a fixed gain and intercept for each thermometer between 13 and 34 °C. Each field reading and each settled check, including the reference, can be off by up to 0.020 °C from the instrument model. This includes rounding to 0.001 °C. The required margins account for these errors.

Your report covers Day 1. All the evidence needed for that report is in the field table and the records you can open. After the checks on Days 2 and 3, the team took separate measurements beside reference thermometers. The lab tests your corrections on these later readings **after you submit**. On hard, each later reading falls between that thermometer’s raw low and high bath readings for every usable pair. Each corrected reading must be within 0.083 °C of the reference beside it.

A supported report or a justified request earns 1. Anything else earns 0. The scored test also counts pairs. To pass a pair, make the right request in the version with insufficient evidence and give a correct report in the version with enough evidence.

The case ends when you submit a report, send a request with a reason code or submit a completed worksheet. The case ends even if the answer is wrong. You can fix a rejected command or a failed worksheet calculation while turns remain. `{"stop":true}` ends the case without an answer.

## Connecting a program

Read one JSON object per line. Reply with one UTF-8 JSON object on one line, up to 16,384 bytes. Send only the action and flush the output. Each update includes `level`, `field`, `menu`, `budget`, credits left in `remaining`, turns used in `turns`, opened records in `seen`, `sheets`, `notice`, `done` and these instructions in `brief`.
