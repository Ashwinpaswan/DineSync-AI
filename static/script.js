// Change theme during registration

function changeTheme(avatar) {

    document.body.classList.remove("male", "female");
    document.body.classList.add(avatar);

}


// Automatic greeting

const hour = new Date().getHours();

let greeting = "Good Evening";

if (hour < 12) {
    greeting = "Good Morning";
} else if (hour < 17) {
    greeting = "Good Afternoon";
}

const greetingElement = document.getElementById("greeting");

if (greetingElement) {
    greetingElement.textContent = greeting;
}


// Current date

const dateElement = document.getElementById("current-date");

if (dateElement) {

    dateElement.textContent = new Date().toLocaleDateString(
        "en-IN",
        {
            weekday: "long",
            day: "numeric",
            month: "long"
        }
    );

}


// Registration theme initialization

const selectedAvatar = document.querySelector(
    'input[name="avatar"]:checked'
);

if (selectedAvatar) {
    changeTheme(selectedAvatar.value);
}


// Upcoming modules

function comingSoon(moduleName) {

    alert(moduleName + " will be available in the upcoming stage!");

}



// DineSync Management Smooth Navigation

document.addEventListener("DOMContentLoaded", () => {

    if (!document.body.classList.contains("management-ui")) {
        return;
    }

    document.querySelectorAll('a[href^="#"]').forEach(link => {

        link.addEventListener("click", event => {

            const target = document.querySelector(
                link.getAttribute("href")
            );

            if (target) {

                event.preventDefault();

                target.scrollIntoView({

                    behavior: window.matchMedia(
                        "(prefers-reduced-motion: reduce)"
                    ).matches ? "auto" : "smooth",

                    block: "start"

                });

            }

        });

    });

});// DineSync Management Smooth Navigation

document.addEventListener("DOMContentLoaded", () => {

    if (!document.body.classList.contains("management-ui")) {
        return;
    }

    document.querySelectorAll('a[href^="#"]').forEach(link => {

        link.addEventListener("click", event => {

            const target = document.querySelector(
                link.getAttribute("href")
            );

            if (target) {

                event.preventDefault();

                target.scrollIntoView({

                    behavior: window.matchMedia(
                        "(prefers-reduced-motion: reduce)"
                    ).matches ? "auto" : "smooth",

                    block: "start"

                });

            }

        });

    });

});