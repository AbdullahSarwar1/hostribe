document.querySelectorAll('input[type="password"]').forEach((input) => {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "toggle";
  button.textContent = "Show password";
  button.addEventListener("click", () => {
    const hidden = input.type === "password";
    input.type = hidden ? "text" : "password";
    button.textContent = hidden ? "Hide password" : "Show password";
  });
  input.after(button);
});

document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!confirm(form.dataset.confirm)) event.preventDefault();
  });
});

const expense = document.getElementById("expense");

if (expense) {
  const update = () => {
    const exact = expense.elements.split_type.value === "exact";
    const amount = Number(expense.elements.amount.value) || 0;
    let count = 0;
    let sum = 0;
    expense.querySelectorAll(".split").forEach((row) => {
      const used = row.querySelector('input[type="checkbox"]').checked;
      const share = row.querySelector('input[type="number"]');
      share.hidden = !exact;
      share.disabled = !exact || !used;
      if (used) {
        count += 1;
        sum += Number(share.value) || 0;
      }
    });
    let text = "Select at least one member";
    if (count) {
      text = exact
        ? `Allocated ${sum.toFixed(2)} of ${amount.toFixed(2)}`
        : `About ${(amount / count).toFixed(2)} each`;
    }
    document.getElementById("preview").textContent = text;
  };
  expense.addEventListener("input", update);
  update();
}
