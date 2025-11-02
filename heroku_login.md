# Heroku CLI Login Commands

## Interactive Login (Recommended)
```bash
heroku login
```
This will open your browser for authentication.

## Interactive Login (Command Line)
```bash
heroku login -i
```
This prompts you to enter email and password in the terminal.

## Check Authentication Status
```bash
heroku auth:whoami
```

## After Login - Check App Logs
```bash
heroku logs --tail -a bdcflaskapi
```
View live streaming logs.

```bash
heroku logs -n 200 -a bdcflaskapi
```
View last 200 lines of logs.

## Check App Status
```bash
heroku ps -a bdcflaskapi
```
Check if dynos are running.

```bash
heroku apps:info -a bdcflaskapi
```
Get app information.

