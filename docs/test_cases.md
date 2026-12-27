# Manual UI test plan

Run the app with `streamlit run app.py`. These checks are intended for a local
browser session; automated database coverage lives in `tests/test_db.py`.

| Test ID | Feature | Steps | Expected Result | Status |
| --- | --- | --- | --- | --- |
| UI-01 | Empty state | Start with no `vehicle.db`; open Overview | Database is created and a welcoming zero-state message points to the Garage Assistant for sample data | Not run |
| UI-02 | Sample data | Open Garage Assistant and select **Load sample service records** | Twelve services across three vehicles load; analytics populate | Not run |
| UI-03 | Add record | Submit a valid vehicle, preset service, date, and positive cost | Record saves; vehicle number is uppercase; success toast appears | Not run |
| UI-04 | Custom service | Choose **Other (Custom)**; leave custom name blank and submit, then retry with a name | Blank name shows an error; named service can be saved | Not run |
| UI-05 | Add validation | Try a blank vehicle, blank custom type, zero cost, and an invalid date | Clear validation feedback; invalid record is not saved | Not run |
| UI-06 | Dashboard KPIs | Add one or more records; inspect four cards | Count, spend, most-common service/share, and unique vehicle count are correct | Not run |
| UI-07 | Service analytics | Inspect cost summary and charts | Grouped costs match the summary, horizontal bars, and donut shares | Not run |
| UI-08 | Assistant filters | Select a vehicle, service type, and date boundaries in Garage Assistant; ask about spending | Assistant's service/spend answers respect filters; Overview remains unfiltered | Not run |
| UI-09 | Maintenance tracker | Add multiple dates for two vehicles | Each vehicle shows its newest matching date and elapsed days | Not run |
| UI-10 | History filters | Search text, select vehicle/type filters, and set date bounds | Newest-first results include only matching records | Not run |
| UI-11 | CSV export | Apply history filters and download CSV | CSV downloads with only the filtered service records and readable headers | Not run |
| UI-12 | Edit record | Open management expander, change fields, and save | Selected row updates and the dashboard/history refresh | Not run |
| UI-13 | Delete record | Attempt delete without confirmation, then confirm and retry | First attempt is unavailable; second removes only the selected record | Not run |
| UI-14 | Clear all | In Garage Assistant, click **Clear All Data** without checking confirmation; then check and clear | Clear is disabled until confirmed; service records, garage jobs, and chat history are removed | Not run |
| UI-15 | Tie handling | Create equal counts for two service types | KPI names both tied types and reports the per-type count/share | Not run |
| UI-16 | Create garage job | Open **Live Garage Jobs**; enter vehicle, work, garage, drop-off date, estimate date, status, and estimated cost | Job appears in the live queue with uppercase vehicle and a due-date summary | Not run |
| UI-17 | Job status | Change an open job to **Waiting for parts** or **In progress** | New status is saved and shown in the job queue | Not run |
| UI-18 | Completion tracking | Mark an open job **Completed**; enter actual completion date and final cost | Job shows completed; one matching service appears in Service History and analytics | Not run |
| UI-19 | Completion validation | Mark an open job completed without an actual date or final cost | Clear validation error; job remains open and no history row is added | Not run |
| UI-20 | Overdue job | Set an active job's estimated completion date in the past; ask the assistant which jobs are overdue | Queue labels the job overdue; assistant identifies the overdue vehicle/job | Not run |
| UI-21 | Chart motion | Open the Overview and scroll the charts into view | Charts draw in from blank on page open and reveal as they enter the viewport | Not run |
| UI-22 | Reduced motion | Enable reduced motion in the operating-system/browser accessibility settings and reload | Charts remain visible without scroll or transition animation | Not run |
| UI-23 | Donut layout | Inspect spend charts on a desktop and narrow window | Spend-by-service bars appear above the donut; donut labels stay in a vertical legend beside it without covering the circle | Not run |
| UI-24 | Monthly chart baseline | Inspect monthly spend chart with records | Y-axis starts at ₹0 and the area baseline is visible | Not run |
| UI-25 | Assistant suggestions | Open Garage Assistant with no chat history and select a suggested question | Suggestion is answered in the same chat as a typed question | Not run |
| UI-26 | Due-job questions | Create active jobs for two vehicles due today; ask how many vehicles are due today; select one vehicle and repeat | Answer reports the matching due vehicle(s) and honors the selected vehicle | Not run |
| UI-27 | Spend comparison | Record dated service costs for today and yesterday; ask for a comparison | Assistant returns both totals, service counts, and the change; selected filters are respected | Not run |
| UI-28 | Profit limitation | Ask how much profit was made today compared with yesterday | Assistant states that revenue is not tracked and provides a spend comparison instead | Not run |
| UI-29 | Service-type spend | Ask for spend by service type | Assistant returns category totals instead of interpreting the prompt as total spend | Not run |
| UI-30 | Controls placement | Inspect the app navigation and assistant tab | No Garage Controls sidebar appears; filters and data controls are only in Garage Assistant | Not run |
