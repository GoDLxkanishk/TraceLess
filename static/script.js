
const learnBtn = document.getElementById("learnBtn");
const message = document.getElementById("message");

learnBtn.addEventListener("click", function () {
    message.textContent =
        "Your online habits matter. Start by reviewing " +
        "your privacy settings and limiting unnecessary " +
        "sharing of personal information.";
});
