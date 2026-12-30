# Build the Power BI report

A click-by-click guide for a first Power BI report. It needs only Power BI Desktop (free, Windows)
and one Excel file. No Snowflake account. Allow about an hour.

You will build three pages: the experiment readout, funnel and growth, and retention. The report shown in
the [README](../README.md#power-bi-report) is a shorter two-page version.

## 1. Get the files

Download these from [`bi/powerbi/`](powerbi/) into one folder. Open each file on GitHub and use the
**Download raw file** button.

| File | What it is |
|---|---|
| `product_experimentation.xlsx` | All the data, as eight tables |
| `measures.dax` | All the formulas, ready to paste once |
| `theme.json` | Colors |

If you don't have Power BI Desktop, install it from the Microsoft Store.

## 2. Load the data

1. Open Power BI Desktop and start a **Blank report**.
2. **Home > Excel workbook**, then pick `product_experimentation.xlsx`.
3. In the Navigator window, tick these eight names. Skip the ones that start with `sheet_`, which are the same
   data twice.
   `dim_date`, `dim_platform`, `fct_experiment_exposures`, `guardrails`, `mart_cohort_retention`,
   `mart_funnel_steps`, `mart_growth_daily`, `mart_subscription_monthly`
4. Click **Load** and wait for it to finish.
5. Check the dates. Open **Table view** (left edge). If any of these columns shows whole numbers such as
   46027, click it and set **Column tools > Data type** to **Date**. The numbers are Excel's way of
   storing dates, so nothing is lost.
   - `dim_date`: `date_day` and `month_start`
   - `fct_experiment_exposures`: `first_exposure_date`
   - `mart_funnel_steps`: `session_date`
   - `mart_growth_daily`: `date_day`
6. Save the file as `product_experimentation.pbix`.

**Check:** the **Data** pane on the right lists the eight tables.

## 3. Connect the tables

1. **Modeling > Manage relationships**. Power BI may have guessed some already.
2. You want exactly these four. Edit or add with **New**, and delete any others.

   | From (many) | To (one) |
   |---|---|
   | `fct_experiment_exposures[device]` | `dim_platform[device]` |
   | `mart_funnel_steps[device]` | `dim_platform[device]` |
   | `mart_funnel_steps[session_date]` | `dim_date[date_day]` |
   | `mart_growth_daily[date_day]` | `dim_date[date_day]` |

3. For each one, set **Cardinality** to *Many to one* and **Cross-filter direction** to *Single*. The last one
   may start as *One to one*, so change it.

The other tables stay unconnected on purpose. They are finished summaries.

4. Open **Table view** (left edge), click `dim_date`, then **Table tools > Mark as date table** and choose
   `date_day`.
5. Click `dim_platform`, click the `platform` column, then **Column tools > Sort by column > platform_order**.

**Check:** in **Model view** (left edge) you see four lines, each with a `1` at the `dim_` end and a `*` at the
other end.

## 4. Add the formulas

1. Open **DAX query view** (left edge).
2. Open `measures.dax` in Notepad, copy everything, and paste it over whatever is in the query window.
3. Click **Run**. The results should match this table:

   | platform | Users | Lift pts | Lift low | Lift high | Latency change pct |
   |---|---|---|---|---|---|
   | Desktop web | 10,673 | 3.4 | 1.7 | 5.2 | 3.3 |
   | Mobile web | 9,207 | 1.0 | -0.9 | 2.9 | 2.8 |
   | iOS | 5,993 | 2.0 | -0.4 | 4.3 | 4.0 |
   | Android | 13,957 | -0.3 | -1.8 | 1.3 | 18.1 |

4. Click **Update model with changes** and confirm. All the formulas are now in your model.
5. Go to **Report view** (left edge).

If the numbers differ, check the first relationship in step 3.

**Set how numbers look.** Click a measure in the Data pane, then use **Measure tools**:

| Measure | Format | Decimals |
|---|---|---|
| `Conversion old`, `Conversion new`, `Retention`, `Average stickiness`, `Monthly churn` | Percentage | 1 |
| `Lift pts`, `Lift low`, `Lift high`, `Latency change pct` | Decimal number | 1 |
| `Lift p-value`, `Split check p-value` | Decimal number | 3 |
| `Users in test`, `Latest MAU` | Whole number, with thousands separator | 0 |

**Apply the colors.** **View > Themes** (open the drop-down) **> Browse for themes**, then pick `theme.json`. In
some versions this is **Design > Import theme**.

## 5. Page 1: Experiment readout

Double-click the page tab at the bottom and name it `Experiment readout`. To start each visual, click an
empty part of the page first, then click the visual's icon in the **Visualizations** pane.

1. **Title.** **Insert > Text box**: `Ship the new checkout on web, hold Android`.
   Below it, in smaller text: `Simulated user behaviour, fitted to public Olist order data.`
2. **Cards.** Add a **Card** visual for each of `Users in test`, `Conversion old`, `Conversion new`,
   `Lift pts` and `Lift p-value`. Line them up under the title.
3. **Lift by platform.** Add a **Clustered bar chart**.
   - **Y-axis:** `dim_platform[platform]`. **X-axis:** `Lift pts`.
   - Open the **Analytics** pane (magnifying glass icon) **> Error bars** and turn them on. Set **Type** to
     *By field*, **Upper bound** to `Lift high`, **Lower bound** to `Lift low`.
   - In **Format visual > General > Title**, write `Conversion lift in points, with 95% intervals`.
4. **Latency by platform.** Copy that chart (Ctrl+C, Ctrl+V) and change it.
   - **X-axis:** `Latency change pct`. **Error bars:** `Latency high` and `Latency low`.
   - In the Analytics pane, add a **constant line** on the X-axis at `5`.
   - Title: `Checkout latency change in %, limit is +5`.
5. **Guardrails.** Add a **Table** with every column of `guardrails`, in order.

**Check:** the cards read 39,830, 67.3%, 68.6%, 1.3 and 0.004. Android is the only latency bar far past the line.

## 6. Page 2: Funnel and growth

Click **+** next to the page tab and name the page `Funnel and growth`.

1. **Slicers.** Add a **Slicer** with `dim_platform[platform]`, and another with `dim_date[month_name]`.
2. **Funnel.** Add a **Funnel** visual. **Category:** `mart_funnel_steps[step]`. **Values:** `Sessions at step`.
3. **Cards.** `Latest MAU`, `Average stickiness`, `Total net revenue`.
4. **Active users.** Add a **Line chart**. **X-axis:** `mart_growth_daily[date_day]`. If it shows Year, Quarter,
   Month, open the field's drop-down and pick `date_day` instead of *Date Hierarchy*. **Y-axis:** `mau`.
5. **Revenue.** Add a **Clustered column chart**. **X-axis:** `dim_date[month_name]`. **Y-axis:** `Total net revenue`.
   Use **... > Sort axis** to sort by `month_name`, ascending.

**Check with nothing selected:** the funnel starts at 2,353,469 visits and ends at 16,881 subscribes. The cards
read 74,486, 12.0% and about 33.4M (Brazilian reais).

The platform slicer changes only the funnel, because active users and revenue are not split by platform.
MAU climbs steeply through January because its 28-day window is still filling.
August has two days of data, so its revenue bar is short.

## 7. Page 3: Retention

Add a page named `Retention`.

1. **Retention curves.** Add a **Line chart**. **X-axis:** `mart_cohort_retention[week_number]`. **Y-axis:**
   `Retention`. **Legend:** `signup_month`. If the X-axis shows a sum, open its drop-down and pick
   **Don't summarize**.
2. **Churn.** Add a **Matrix**. **Rows:** `mart_subscription_monthly[month]`. **Columns:** `tier`. **Values:**
   `Monthly churn`. January is blank because nobody had subscribed yet.
3. **Recurring revenue.** Add a **Stacked column chart**. **X-axis:** `month`. **Y-axis:** `ending_mrr`. **Legend:**
   `tier`. Sort the axis by `month`, ascending.

**Check:** January signups start at 36.0% in week 1 and end at 18.4% in week 12. Total churn is 18.8% in July.

## 8. Finish

1. Save. Take a screenshot of each page.
2. Put the screenshots in `docs/figures/` and show them in the README. The `.pbix` stays out of this repo because
   Power BI saves your Windows username and folder paths inside it.

You don't need to publish online for a portfolio. The file and the screenshots are enough.

## Later: switch to Snowflake

Once the [cloud path](../docs/cloud_setup.md) has run, connect with **Get data > Snowflake**, role `REPORTER`,
schema `MARTS`. `fct_experiment_exposures`, `mart_growth_daily`, `mart_cohort_retention` and
`mart_subscription_monthly` have the same names there. `bi/export_powerbi_workbook.py` shows the short queries that
reshape them and build the other tables.
