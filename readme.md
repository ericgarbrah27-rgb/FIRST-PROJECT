
---

## 🛠️ Step 1: Initial Setup

We need to create an isolated Python environment for this project.

1.  **Open the VS Code Terminal**:
    -   Press **Ctrl + `  ** (the backtick key, usually next to the `1` key).
    -   This opens a terminal at the bottom of VS Code. Make sure it's a **PowerShell** terminal.

2.  **Create the Virtual Environment**:
    -   In the terminal, run this command to create a folder named `.venv` for the environment:
        ```powershell
        python -m venv .venv
        ```

3.  **Activate the Virtual Environment**:
    -   Run this command to activate it:
        ```powershell
        .\.venv\Scripts\Activate.ps1
        ```
    -   Once successful, your terminal prompt will change to show `(.venv)` at the beginning. This means your virtual environment is active!

---

##  Step 2: Install All Required Packages

Now, we'll install all the libraries the project depends on.

1.  Make sure your `(.venv)` is still active in the terminal.
2.  Run this command to install everything from the `requirements.txt` file:
    ```powershell
    pip install -r requirements.txt
    ```
    This will install Django, and everything else needed.

---

##  Step 3: Set Up the Database

This project uses a simple file-based database(SQlite3). We just need to apply the existing structure.

1.  In the VS Code terminal (with `(.venv)` active), run this command:
    ```powershell
    python manage.py migrate
    ```
    This will create a `db.sqlite3` file in your project folder.

---

##  Step 4: Create Your Admin Account

You need a "superuser" account to log in as an administrator.

1.  In the VS Code terminal, run:
    ```powershell
    python manage.py createsuperuser
    ```
2.  Follow the prompts to choose a username, email, and a secure password.

---

##  Step 5: Run the Application!

1.  In the VS Code terminal, run:
    ```powershell
    python manage.py runserver
    ```
2.  Open your web browser and go to this address:
    -   **http://127.0.0.1:8000/**

You should now see the AmaliTech Payroll login page. You can log in with the admin account you created in Step 5.

---

## How to Stop and Restart the Server

-   To **stop** the server, go to the VS Code terminal and press **Ctrl + C**.
-   To **restart** it later, just make sure you activate the virtual environment first (`.\.venv\Scripts\Activate.ps1`) and then run `python manage.py runserver` again.