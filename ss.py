from pathlib import Path
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Khata & Split", layout="wide")

DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)
KHATA_FILE = DATA_DIR / "khata_entries.csv"
GROUP_FILE = DATA_DIR / "group_expenses.csv"

KHATA_COLS = [
    "date",
    "customer",
    "phone",
    "entry_type",  # Credit (Udharo) | Payment Received
    "channel",     # Cash | QR/Wallet | Bank
    "amount",
    "note",
]
GROUP_COLS = ["date", "title", "paid_by", "amount", "participants"]


def load_csv(path: Path, cols: list[str]) -> pd.DataFrame:
    if path.exists():
        df = pd.read_csv(path)
        for c in cols:
            if c not in df.columns:
                df[c] = ""
        return df[cols]
    return pd.DataFrame(columns=cols)


def save_csv(df: pd.DataFrame, path: Path) -> None:
    df.to_csv(path, index=False)


def compute_balances(khata_df: pd.DataFrame) -> pd.DataFrame:
    if khata_df.empty:
        return pd.DataFrame(columns=["customer", "phone", "balance", "reminder"])
    work = khata_df.copy()
    work["amount"] = pd.to_numeric(work["amount"], errors="coerce").fillna(0.0)
    work["signed"] = work.apply(
        lambda r: r["amount"] if r["entry_type"] == "Credit (Udharo)" else -r["amount"],
        axis=1,
    )
    grouped = (
        work.groupby("customer", as_index=False)
        .agg(phone=("phone", "last"), balance=("signed", "sum"))
        .sort_values("balance", ascending=False)
    )
    grouped["reminder"] = grouped.apply(
        lambda r: (
            f"Namaste {r['customer']}, your pending khata balance is NPR {r['balance']:,.2f}. "
            "Please settle when convenient."
            if r["balance"] > 0
            else "Settled"
        ),
        axis=1,
    )
    return grouped


def settle_group_debts(group_df: pd.DataFrame) -> tuple[pd.Series, list[str]]:
    balances: dict[str, float] = {}
    for _, row in group_df.iterrows():
        payer = str(row["paid_by"]).strip()
        amount = float(row["amount"])
        people = [p.strip() for p in str(row["participants"]).split(",") if p.strip()]
        if not people:
            continue
        share = amount / len(people)
        balances[payer] = balances.get(payer, 0.0) + amount
        for person in people:
            balances[person] = balances.get(person, 0.0) - share

    series = pd.Series(balances, dtype=float).round(2)
    debtors = [[k, -v] for k, v in series.items() if v < -0.01]
    creditors = [[k, v] for k, v in series.items() if v > 0.01]
    debtors.sort(key=lambda x: x[1], reverse=True)
    creditors.sort(key=lambda x: x[1], reverse=True)

    transfers: list[str] = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        d_name, d_amt = debtors[i]
        c_name, c_amt = creditors[j]
        pay = min(d_amt, c_amt)
        transfers.append(f"**{d_name}** pays **{c_name}** **NPR {pay:,.2f}**")
        debtors[i][1] -= pay
        creditors[j][1] -= pay
        if debtors[i][1] <= 0.01:
            i += 1
        if creditors[j][1] <= 0.01:
            j += 1

    return series, transfers


khata_df = load_csv(KHATA_FILE, KHATA_COLS)
group_df = load_csv(GROUP_FILE, GROUP_COLS)

st.title("Khata & Split")
st.caption("Simple shop udharo ledger, end-of-day cash/wallet reconciliation, and group bill settlement.")

tab1, tab2 = st.tabs(["Shop Khata & Reconciliation", "Group Expense Splitter"])

# ---------------------------------------------------------------------------
# TAB 1: SHOP KHATA & END-OF-DAY RECONCILIATION
# ---------------------------------------------------------------------------
with tab1:
    left, right = st.columns([1, 2], gap="large")

    with left:
        st.subheader("Record Entry")
        with st.form("khata_form", clear_on_submit=True):
            entry_date = st.date_input("Date")
            customer = st.text_input("Customer Name", placeholder="Sita Sharma")
            phone = st.text_input("Phone (optional)", placeholder="98XXXXXXXX")
            entry_type = st.selectbox("Type", ["Credit (Udharo)", "Payment Received"])
            channel = st.selectbox("Channel", ["Cash", "QR/Wallet", "Bank"])
            amount = st.number_input("Amount (NPR)", min_value=1.0, step=10.0, value=100.0)
            note = st.text_input("Note", placeholder="Groceries / tea")
            submitted = st.form_submit_button("Save Entry", use_container_width=True)

        if submitted:
            if not customer.strip():
                st.error("Customer name is required.")
            else:
                new_row = pd.DataFrame(
                    [
                        {
                            "date": str(entry_date),
                            "customer": customer.strip(),
                            "phone": phone.strip(),
                            "entry_type": entry_type,
                            "channel": channel,
                            "amount": float(amount),
                            "note": note.strip(),
                        }
                    ]
                )
                khata_df = pd.concat([khata_df, new_row], ignore_index=True)
                save_csv(khata_df, KHATA_FILE)
                st.success("Saved to khata ledger.")

    with right:
        st.subheader("End-of-Day Reconciliation")
        recon_date = st.selectbox(
            "Select Date",
            options=sorted(khata_df["date"].unique(), reverse=True) if not khata_df.empty else [str(pd.Timestamp.today().date())],
        )

        if not khata_df.empty:
            day_df = khata_df[khata_df["date"] == recon_date].copy()
            day_df["amount"] = pd.to_numeric(day_df["amount"], errors="coerce").fillna(0.0)
            received = day_df[day_df["entry_type"] == "Payment Received"]
            credit = day_df[day_df["entry_type"] == "Credit (Udharo)"]

            cash_in = received[received["channel"] == "Cash"]["amount"].sum()
            wallet_in = received[received["channel"] == "QR/Wallet"]["amount"].sum()
            bank_in = received[received["channel"] == "Bank"]["amount"].sum()
            udharo_out = credit["amount"].sum()

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Cash Received", f"NPR {cash_in:,.0f}")
            c2.metric("QR / Wallet In", f"NPR {wallet_in:,.0f}")
            c3.metric("Bank In", f"NPR {bank_in:,.0f}")
            c4.metric("New Udharo", f"NPR {udharo_out:,.0f}")

            counted_cash = st.number_input("Physical Cash Counted at Closing (NPR)", min_value=0.0, value=float(cash_in), step=50.0)
            diff = counted_cash - cash_in
            if abs(diff) < 0.01:
                st.success("Cash drawer matches ledger exactly.")
            elif diff > 0:
                st.warning(f"Cash drawer is OVER by NPR {diff:,.2f}.")
            else:
                st.error(f"Cash drawer is SHORT by NPR {abs(diff):,.2f}.")

            fig, ax = plt.subplots(figsize=(6, 3))
            channels = ["Cash", "QR/Wallet", "Bank"]
            totals = [
                received[received["channel"] == ch]["amount"].sum() for ch in channels
            ]
            ax.bar(channels, totals)
            ax.set_ylabel("NPR")
            ax.set_title(f"Collections by Channel ({recon_date})")
            st.pyplot(fig, clear_figure=True)

        st.subheader("Customer Balances & Reminders")
        balances_df = compute_balances(khata_df)
        st.dataframe(balances_df, use_container_width=True, hide_index=True)

        if not khata_df.empty:
            st.download_button(
                "Download Khata CSV",
                data=khata_df.to_csv(index=False).encode("utf-8"),
                file_name="khata_entries.csv",
                mime="text/csv",
            )
            with st.expander("All Ledger Entries"):
                st.dataframe(khata_df, use_container_width=True, hide_index=True)
                if st.button("Clear All Khata Data"):
                    khata_df = pd.DataFrame(columns=KHATA_COLS)
                    save_csv(khata_df, KHATA_FILE)
                    st.rerun()

# ---------------------------------------------------------------------------
# TAB 2: GROUP EXPENSE SPLITTER
# ---------------------------------------------------------------------------
with tab2:
    left_g, right_g = st.columns([1, 2], gap="large")

    with left_g:
        st.subheader("Add Group Bill")
        with st.form("group_form", clear_on_submit=True):
            g_date = st.date_input("Bill Date", key="g_date")
            title = st.text_input("Expense Title", placeholder="Pizza / Taxi")
            paid_by = st.text_input("Paid By", placeholder="Aarav")
            amount_g = st.number_input("Total Amount (NPR)", min_value=1.0, step=50.0, value=1200.0)
            participants = st.text_input(
                "Split Among (comma-separated)",
                placeholder="Aarav, Bina, Dipak",
            )
            g_submit = st.form_submit_button("Add Bill", use_container_width=True)

        if g_submit:
            clean_people = [p.strip() for p in participants.split(",") if p.strip()]
            if not title.strip() or not paid_by.strip() or len(clean_people) < 2:
                st.error("Enter a title, payer, and at least 2 participants.")
            else:
                new_g = pd.DataFrame(
                    [
                        {
                            "date": str(g_date),
                            "title": title.strip(),
                            "paid_by": paid_by.strip(),
                            "amount": float(amount_g),
                            "participants": ", ".join(clean_people),
                        }
                    ]
                )
                group_df = pd.concat([group_df, new_g], ignore_index=True)
                save_csv(group_df, GROUP_FILE)
                st.success("Group bill added.")

    with right_g:
        st.subheader("Settlement Plan")
        if group_df.empty:
            st.info("Add at least one group bill on the left to calculate who pays whom.")
        else:
            net_series, transfers = settle_group_debts(group_df)
            if transfers:
                for line in transfers:
                    st.markdown(f"- {line}")
            else:
                st.success("Everyone is settled up.")

            fig2, ax2 = plt.subplots(figsize=(6, 3))
            net_series.sort_values().plot(kind="barh", ax=ax2)
            ax2.axvline(0, linewidth=1)
            ax2.set_xlabel("Net Balance (NPR)")
            ax2.set_title("Group Net Position (+ gets back, - owes)")
            st.pyplot(fig2, clear_figure=True)

            st.subheader("Recorded Bills")
            st.dataframe(group_df, use_container_width=True, hide_index=True)
            if st.button("Clear All Group Bills"):
                group_df = pd.DataFrame(columns=GROUP_COLS)
                save_csv(group_df, GROUP_FILE)
                st.rerun()

