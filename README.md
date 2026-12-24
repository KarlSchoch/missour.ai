# missour.ai

Has separate environments for ML Experiments and Web Application. Changes in ML experiments do not affect the production web app environment.

- The ML environment is pinned to Python 3.11.6 via Pyenv and Poetry.
- The web application runs on Python 3.11.x inside Docker images.

## Prerequisites

Make sure you have the following tools installed:

- Docker
- Node.js (for running the Vite dev server)
- Poetry: For managing the ML Environment

Get OpenAI API Key and store in `.env` file as `OPENAI_API_KEY` (ensure that this is in your `.gitignore`!)

## Web Application
UI contributors: read [Frontend implementation and browser validation](planning/FrontendImplementationGuide.md).
Run `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-ui.ps1` for
desktop/mobile layout and screenshot checks. `scripts/test-all.ps1` includes these
checks alongside frontend, backend and opt-in live YouTube tests.

Pricing operators: see [Pricing administration and model-change procedures](planning/PricingAdministrationOperations.md) for the usage-page workflow, confirmation API, and production startup validation.

The web application combines a Django backend that exposes APIs and serves the HTML shell with a React frontend built with Vite. Django runs inside a container, while Vite handles hot-reload and asset delivery during development.

### Server Setup
1) Clone the repo on the server:
   - `git clone https://github.com/KarlSchoch/missour.ai.git`
   - `cd missour.ai`
2) On a new Ubuntu 24.04 LTS server, run the setup script. This installs Docker, Netdata, basic-auth tooling, and UFW firewall rules. Reference the [Logging and Monitoring section of the README](#logging) for Netdata access and security details.
   - `chmod +x server-setup.sh`
   - `sudo CONFIGURE_UFW=true ./server-setup.sh`
3) Copy data from the old droplet to the new one (two options):
   - Pull from the old server:
      - `rsync -av -e "ssh -i ~/.ssh/id_missour_ai" root@OLD_IP:~/missour.ai/.env ./missour.ai/`
      - `rsync -av -e "ssh -i ~/.ssh/id_missour_ai" root@OLD_IP:~/missour.ai/.env.prod ./missour.ai/`
      - `rsync -av -e "ssh -i ~/.ssh/id_missour_ai" root@OLD_IP:~/missour.ai/missourai_django/db.sqlite3 ./missour.ai/missourai_django/`
      - `rsync -av -e "ssh -i ~/.ssh/id_missour_ai" root@OLD_IP:~/missour.ai/missourai_django/media/ ./missour.ai/missourai_django/media/`
   - Push to the new server:
      - `rsync -av -e "ssh -i ~/.ssh/id_missour_ai" ./missour.ai/.env root@NEW_IP:~/missour.ai/`
      - `rsync -av -e "ssh -i ~/.ssh/id_missour_ai" ./missour.ai/.env.prod root@NEW_IP:~/missour.ai/`
      - `rsync -av -e "ssh -i ~/.ssh/id_missour_ai" ./missour.ai/missourai_django/db.sqlite3 root@NEW_IP:~/missour.ai/missourai_django/`
      - `rsync -av -e "ssh -i ~/.ssh/id_missour_ai" ./missour.ai/missourai_django/media/ root@NEW_IP:~/missour.ai/missourai_django/media/`
   - `rsync` uses SSH for transport; authenticate with a key in `~/.ssh/authorized_keys` on each droplet (agent forwarding avoids copying private keys to servers).

**Development**
1) Create the shared secrets file and the development runtime file:
   - `cp .env.example .env`
   - `cp .env.dev.example .env.dev`
   - Set `SECRET_KEY`, `OPENAI_API_KEY`, and the other secrets in `.env`.
   - Keep development behavior, model selection, and concurrency settings in `.env.dev`.
   - `MODEL_ENV=dev` prevents external model calls. Change it deliberately to `test` or `prod` only when real calls are intended.
   - Recreate the containers after changing either environment file by adding `--force-recreate` to the `docker compose up` command.
2) Start dev stack with hot reload (Django + Vite):  
   `docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build`  
   - Binds the whole repo into the container for live code/template changes.  
   - Runs Django `runserver` on 8000 and Vite dev server on 5173.  
   - `DJANGO_VITE_DEV=true` ensures HMR; APIs are proxied via the dev server.
3) Stop with `docker compose down` (add `-v` if you want to drop the dev SQLite/media data).
4) Dependencies and volumes (dev):
   - Python deps (`pyproject.toml`/`poetry.lock`): restart the dev container; the dev entrypoint runs `poetry install` on startup. If the venv gets stale, remove the `venv` volume.
   - System deps or Dockerfile changes: rebuild with `docker compose -f docker-compose.dev.yml up --build`.
   - Frontend deps (`frontend/package.json`): run `docker compose -f docker-compose.dev.yml run --rm frontend npm install`. If you see Rollup optional-deps errors, remove `frontend/node_modules` on the host before reinstalling.

**Production**
- Create `.env` from `.env.example` for secrets and host-specific values, and create `.env.prod` from `.env.prod.example` for production runtime and model settings.
- After migrations run, assign users who need organization-wide usage access to the `Usage Viewers` Django group. Assign users who maintain model and task pricing to `Usage Pricing Managers`. These groups are intentionally independent; superusers receive both permissions through Django automatically.
- Build and run the app behind Nginx (HTTPS, clean URLs):  
  `docker compose up --build`
  - Runs `manage.py migrate` on startup, then uvicorn serving ASGI (internally on `web:8000`).  
  - Nginx terminates TLS and proxies requests to the Django container.  
  - `missourai_django/db.sqlite3` and `missourai_django/media` are bind-mounted for persistence.
  - Production logs are bind-mounted under `logs/` so they survive `docker compose down`: Django web-process logs are in `logs/web/transcription.log`, Celery transcription warnings and errors are in `logs/celery/transcription.log`, Nginx access/error logs are in `logs/nginx/`, and Certbot logs are in `logs/certbot/`. Transcription performance metrics are stored in the database rather than these operational log files.
- Configure log rotation on the host so bind-mounted log files do not grow indefinitely. For example, create a `logrotate` config on the production server and replace `/path/to/missour.ai` with the deployed repo path:
  ```conf
  /path/to/missour.ai/logs/web/*.log
  /path/to/missour.ai/logs/celery/*.log
  /path/to/missour.ai/logs/nginx/*.log
  /path/to/missour.ai/logs/certbot/*.log {
      daily
      rotate 14
      compress
      missingok
      notifempty
      copytruncate
  }
  ```
- First-time cert issuance (once per server):  
  - Comment out port 443 portion of nginx `default.conf` (container will fail due to cert not existing)
  - Create cert: `docker compose run --rm --entrypoint certbot certbot certonly --webroot -w /var/www/certbot -d missour.ai -d www.missour.ai --email you@example.com --agree-tos --no-eff-email`
  - After issuance, comment nginx 443 block within `default.conf` and restart Nginx so it picks up the certs: `docker compose restart nginx`.
- Ensure `.env` includes `DJANGO_ALLOWED_HOSTS=missour.ai,www.missour.ai` and `CSRF_TRUSTED_ORIGINS=https://missour.ai,https://www.missour.ai`.

### Manual transcription failure and progress notifications

For a temporary failure test, set `TRANSCRIPTION_TEST_FAIL_CHUNK=3` in `.env.dev` (1-based; use a file with at least three chunks). The switch requires `DEBUG=True` and fails that chunk after creating its pending usage event but before calling the provider. It works for both serial and concurrent processing. Set it back to `0` after testing. This switch is disabled by default in `.env.dev.example` and ignored when `DEBUG=False`.

Recreate web and Celery after changing environment settings or worker code; Celery does not automatically reload Python edits:

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --force-recreate web celery-worker
```

Allow active jobs to finish before recreating workers. `MODEL_ENV=dev` simulates provider calls; `MODEL_ENV=test` and `prod` make real calls for the other chunks and can incur provider costs even when the overall attempt is nonbillable.

The background-job toast polls every three seconds and updates with the currently active chunk indices. Concurrent processing may show multiple indices, and fast chunks may finish between polls. Failure toasts stay visible until dismissed; completion toasts link to the transcript. Durable delivery/failure records supplement Celery result status. Historical terminal jobs older than 15 minutes are not replayed unless their processing was previously observed in this browser.

### SQLite concurrency

For delivery-gated transcription charges, migration steps, and billing recovery commands, see [Transcription billing implementation notes](planning/TranscriptionBillingImplementationNotes.md).

Django uses SQLite `IMMEDIATE` transactions with a 20-second lock timeout for both web and Celery processes. This acquires writer access at the start of an explicit atomic transaction, avoiding deferred read-to-write upgrades. SQLite still allows only one writer at a time; the timeout is a lock wait, not a provider-request deadline, and does not add application-level retries.

Keep atomic blocks short and external model calls outside them. Pending usage creation commits before the provider request; billing finalization uses a separate transaction. PostgreSQL remains the longer-term solution for higher write concurrency.

After deploying this settings change, let active jobs finish and restart both web and Celery processes (rebuild production images). No database migration is required. Before deployment, validate simultaneous jobs and chunk writes against a separate database, including usage finalization and lock-timeout behavior. Do not blindly retry whole jobs after database failures: some paid provider calls may already have completed.

**Testing**
- _Django tests_: Place tests within `missourai_django/transcription/tests/` directory and run them with executing `poetry run manage.py tests transcription`
- _React/Frontend Tests_: TBD
- _Language Model Mocking_: Since this project requires reaching out to external APIs, we mock these API calls to avoid incurring charges from third party model providers.

### Data Model/Schema
```mermaid
   classDiagram
   class Transcript {
      +id: AutoField (PK)
      +name: CharField(255)
      +transcript_text: TextField(default="")
      +created_at: DateTime(auto_now_add)
   }

   class Topic {
      +id: AutoField (PK)
      +topic: CharField(100, unique?)
      +description: CharField(255, blank=True, default="")
   }

   class Chunk {
      +id: AutoField (PK)
      +transcript_id: FK -> Transcript
      +chunk_text: TextField(default="")
      +topics: ManyToMany(Topic) through Tag (related_name="chunks")
   }

   class Tag {
      +id: AutoField (PK)
      +chunk_id: FK -> Chunk
      +topic_id: FK -> Topic
      +topic_present: BooleanField
      +relevant_section: TextField
      +user_validation: BooleanField
      <<UniqueConstraint("chunk","topic")>>
   }

   %% Core relationships   
   Transcript "1" --> "*" Chunk : has many
   Chunk "*" --> "1" Transcript : FK

   %% Join table connections
   Tag "*" --> "1" Transcript : FK
   Tag "*" --> "1" Chunk : FK
   Tag "*" --> "1" Topic : FK

   %% M2M facade (via through)
   Chunk "*" -- "*" Topic : ManyToMany (through Tag)
```

### Key Configurations

- **Django owns the HTML shell.** Every UI page extends `missourai_django/transcription/templates/transcription/base.html` so that the global navigation, fonts, and `static/transcription/css/style.css` styling are always present.
- **Vite assets are mounted under `/static/`.** The `base: '/static/'` setting in `frontend/vite.config.js` matches Django's `STATIC_URL`, so `{% vite_asset 'src/...' %}` resolves correctly in templates without extra URL rewriting.
- **Dev traffic proxies through Django.** The Vite dev server proxies `'/api'` to `http://localhost:8000/` to reuse Django's session and CSRF cookies while developing React apps (`frontend/vite.config.js` -> `server.proxy`).
- **Initial payloads come from Django views.** Each page view returns an `initial_payload` dictionary that gets serialized with `{{ initial_payload|json_script:"initial-payload" }}` and can be read by React via `document.getElementById('initial-payload')`.  This `initial_payload ` is generated from the view
- **CSRF stays consistent across fetches.** Frontend code imports `getCsrfToken` from `frontend/src/utils/csrf.js`, ensuring POST/PUT/PATCH requests include the same `csrftoken` cookie Django issued.
- **Model Environment**: Since this project relies upon calls to external APIs, manager classes centralize the AI functionality and make it possible to bypass paid calls in development. Set `MODEL_ENV` in `.env.dev` or `.env.prod`: `dev` uses mocked responses, while `test` and `prod` make external calls. Active models are also configured in those runtime files through `TRANSCRIPTION_MODEL`, `SUMMARY_MODEL`, and `TAGGING_MODEL`. Django exposes these values through settings, and the transcription, summary, and tagging managers use them unless an explicit model is supplied by a caller.
- **Celery separates long-running work from page requests.** Django queues work through RabbitMQ using `CELERY_BROKER_URL`, and Celery stores task state/results in the Django database because `CELERY_RESULT_BACKEND = "django-db"` and `django_celery_results` is installed.

### Long Running Tasks
This application has a number of long running tasks, most notably transcribing an audio file.  In order for this to not impact the performance of the application that users experience, we have begun to work on moving those tasks out of Django's Request/Response cycle and into Celery.  This section of the documentation provides an overview of the process and should serve as guidance for transitioning long-running tasks within the application into Celery going forward (currently only the **Upload Audio**/**Transcription Manager** utilizes Celery)

```mermaid
flowchart TB
   subgraph frontend
      some_component["some_component"]
      subgraph base_html["base.html"]
         background_job_notifications['src/background-job-notifications.jsx']
         background_job_notifications-->backgroundjob_list
      end
   end
   some_component-->some_view
   subgraph backend
      subgraph apis
         backgroundjob_list["api:backgroundjob-list"]
      end
      subgraph views["views.py"]
         subgraph some_view["some_view(request)"]
            some_long_running_task_apply_async["some_long_running_task.apply_async()"]
         end
      end
      subgraph tasks["tasks.py"]
         some_long_running_task["some_long_running_task"]
      end
      some_long_running_task-.|"import"|.->views
   end
   RabbitMQ
   some_long_running_task_apply_async--|"Sends message"|-->RabbitMQ
   CeleryWorker["Celery Worker"]
   subgraph Database
      celery_results_tables["Celery Results Tables"]
      application_data_tables[""]
   end
   CeleryWorker-->celery_results_tables
   CeleryWorker-->application_data_tables
```

#### Core Components
##### RabbitMQ
RabbitMQ functions as the intermediary between your Django backend and the celery workers.

Django transparently integrates RabbitMQ and Celery for developers (e.g. you don't need to explicity send tasks to RabbitMQ from the Django backend), but know that when you call `some_celery_task.apply_async()` (see `transcribe_uploaded_audio.apply_async()` within `views.py::upload_audio` for an illustration), _Celery is sending a message from your backend to RabbitMQ that there is a task for the Celery Workers to perform._

##### Celery Workers
The Celery Workers constantly monitor RabbitMQ and, once they receive a message that the backend has assigned them work, they perform the work laid out in the task defined in [`tasks.py`](./missourai_django/transcription/tasks.py).  In order to do this, the Celery worker and the backend have **shared storage volumes**

##### Shared Storage Volumes
As you can see in both the [`docker-compose.dev.yml`](./docker-compose.dev.yml) and [`docker-compose.yml`](./docker-compose.yml), the `celery-worker` and `web` services share the same `volumes` configuration

```yml
volumes:
   - ./missourai_django/db.sqlite3:/app/missourai_django/db.sqlite3
   - ./missourai_django/media:/app/missourai_django/media
```

The `media` portion of the shared volume is used to share large files that are downloaded to the backend that a celery worker needs to be able to access in order to finish its task .  We do this because sending large data files from the backend to RabbitMQ, persisting them on RabbitMQ, and then moving them onto the Celery Worker would be untenable for a number of reasons.  

-The `db.sqlite3` portion is used so that the Celery worker has access to the application's database.  That matters for two related but separate reasons: the worker writes application data through Django models (e.g. placing the transcribed text within a `Transcript` object), and Celery writes task metadata/results to the same database because `CELERY_RESULT_BACKEND` is set to `django-db` within [`settings.py`](./missourai_django/missourai_web_app/settings.py). 


##### BackgroundJob Model
The [`BackgroundJob` model](./missourai_django/transcription/models.py) acts as the connective tissue within the application's DataModel to link Celery Tasks to the actual application object that they create (e.g. Transcripts) and provide useful information for debugging why tasks failed or allowing portions of the application (e.g. the frontend's notifications capability) to check on the status of a given task.

##### Notifications
Users are provided with Mantine UI toast notifcations when background jobs are started, succeed, or fail (see [`background-job-notifications.jsx`](./frontend/src/background-job-notifications.jsx)).  These notifications query the `BackgroundJob` model which we discussed above through the `api:backgroundjob-list` url, exposing a **Read Only** `BackgroundJobViewSet` defined in [`api_views.py`](./missourai_django/transcription/api_views.py) 

In order to ensure that notifications are visible across the entire application (i.e. a user can receive a notification that their audio file has been transcribed while looking at the summaries for another transcript), the `BackgroundJobNotifications` component is mounted within the [`base.html` template](./missourai_django/transcription/templates/transcription/base.html) that acts as the parent for all other Django templates, custom JavaScript, etc.  If you were to put it *lower* within the tree, you would have to remount the `BackgroundJobNotifications` component everywhere that you want it to be visible.

#### Process
Within this section, we go over the "processes" for long running tasks within this application, I have broken up the "Process" section into two different components: Development and Operational.

The rationale for this is that we need to not only succinctly provide developers the information they need to utilize Celery for executing long running within the expectations of this application, but also provide them with an understanding of the process works behind the scenes

##### Development
###### Step 1. Define Task
For any long running tasks that are naturally grouped together like transcribing an audio file, developers should first go into [`tasks.py`](./missourai_django/transcription/tasks.py) and write the logic for that task as if you were in a view.

The key nuance to note here is the `@shared_task` decorator that you should use instead of the `@app.task` decorator.  The `@shared_task` decorator allows for greater import flexibility when compared to `@app.task`, and while that does not currently matter since we are only using the `transcription` application within our larger `missourai_django` project, it provides more flexibility going forward in case we want to use some of these tasks within another application.

###### Step 2. Decide on User Routing
This is important to consider because it has implications on when to create the database object that your Celery task interacts with.

If you are planning on sending a user to a generic page that is independent of the DB object the task is operating on (e.g. you want to send them to `/transcripts` while the job completes), you can create the database object within the Celery Task.

If instead, you want to send them to a page related to the database object the task is geenrating (e.g. you want to send them to the `view_transcripts` page for the Transcript that the Celery task is creating), then you will need to create the transcript object PRIOR TO running the Celery Task and likely add placeholder value(s).  You can see an example of how this is implemented and how it provides necessary information to the next two steps (Creating the `BackgroundJob` instance and Invoking the Task) within the [`upload_audio` view from `views.py`](./missourai_django/transcription/views.py).

```python
transcript = Transcript.objects.create(
      name=name,
      transcript_text=TRANSCRIPTION_PENDING_TEXT,
      created_by=request.user,
)
task_id = celery_uuid()
job = BackgroundJob.objects.create(
      created_by=request.user,
      task_id=task_id,
      kind=BackgroundJob.Kind.TRANSCRIPTION,
      label=f"Transcribe {name}",
      related_object_id=transcript.id,
)

transcribe_uploaded_audio.apply_async(
      args=[
         job.id,
         upload_storage_name,
         transcript.id,
         [topic.id for topic in selected_topics],
      ],
      task_id=task_id,
)
```

###### Step 3. Create BackgroundJob Instance
Still within [`views.py`](./missourai_django/transcription/views.py), create an instance of the `BackgroundJob` model that will hold the relevant information about a job.

One important consideration for the `BackgroundJob` instance is that since it is the expected location to store error data within your application, even though you are creating the instance of the model within `views.py`, you should ensure to store any error data from a failed job within the `tasks.py` file's task definition.

###### Step 4. Invoke Task
Now you can invoke the task, which we recommend doing with `.apply_async()` as opposed to `.delay()`.  The reason for this is because we are using `BackgroundJob`'s `task_id` attribute to look up the status of the Celery Task from the `CELERY_RESULT_BACKEND` (see `BackgroundJobViewSet.list()`'s call to `AsyncResult()` within [`api_views.py`](./missourai_django/transcription/api_views.py)), and `.apply_async()` provides us the ability to specify a `task_id` for when the job is enqued that is not available within `.delay()`.  This allows us to ensure that the services have a common identifier that they can use to communicate.

###### Step 5. Route User


##### Operational
(Complete the mermaid diagram)
1. Define Task

2. Invoke Task

#### Error Visibility
Currently, we provide some feedback on errors within the `BackgroundJob` model through its `error_message` attribute.

An important future improvement, however, is to provide 

### Nginx + Certbot
- The production compose file includes Nginx and Certbot containers with shared volumes for `/etc/letsencrypt` and the webroot challenge.
- The first cert issuance uses the production ACME endpoint (no staging flag). If you want to test without rate limits, add `--staging` to the certbot command.
- Certbot checks for renewals every 12 hours from the `certbot` service command in [`docker-compose.yml`](./docker-compose.yml). `certbot renew` only replaces a certificate when it is actually close to expiry, so certificate file timestamps will not change on every check.
- After a successful renewal, Certbot writes a signal file into the shared webroot volume and the Nginx container automatically runs `nginx -s reload` after noticing that signal.
- You still need to restart Nginx after the very first certificate issuance, or after manual config changes that are unrelated to the renewal flow.
- Certificates persist in Docker volumes (`certbot-etc`, `certbot-var`) on the host; containers mount them at runtime.

### Creating New Pages
This process is still accurate, but will be superseded by a more traditional backend/frontend breakdown using DRF and Next JS while maintaining the Django Admin Panel for User/DB management.

**Overview**
1. Create or update a Django view that prepares any data the page needs and renders a template extending the shared base.
2. Register a URL in `missourai_django/transcription/ui_urls.py` that points to the view so Django can serve the page.
3. Add a new React entry file in `frontend/src` and load it from the template with `{% vite_asset %}`.
4. Expose any required backend APIs under `missourai_django/transcription/api_urls.py` so the React page can fetch data.

#### Step 1 - Scaffold the Django view and template
1. Add (or update) a view in `missourai_django/transcription/views.py` that returns the data React will bootstrap from.  Adding the `apiUrls` and `initial_payload` keys to the payload and responses, respectively, ensure that your React application has access to necessary elements uponinitial startup (you can include other parameters as necessary).
   ```python
   def reports(request):
       payload = {"apiUrls": {"list": "/api/<some-name>/"}}
       return render(request, "transcription/<some-name>.html", {"initial_payload": payload})
   ```
2. Create `missourai_django/transcription/templates/transcription/<some-name>.html` that extends the base layout, mounts a React root, and registers the Vite bundle.  
   - `{% block extra_scripts %}`: Executes code necessary for allowing Django to access React/Vite elements

   ```django
   {% extends "transcription/base.html" %}
   {% load django_vite %} # Boilerplate for integrating Django and Vite
   {% load vite_extras %} # Loads templatetags/vite_extras.py that contains vite_react_refresh

   {% block title %}Reports - missour.ai{% endblock %}

   {% block content %}
   # Create HTLM element node for your page
   <div id="<some-name>-root"></div>
   # Pull `initial_payload` defined in view into the page's HTML as a script with id `initial-payload`
   {{ initial_payload|json_script:"initial-payload" }}
   {% endblock %}

   {% block extra_scripts %}
      # Enables Vite, React, and Django to function in Dev mode
      {% vite_react_refresh %}
      {% vite_hmr_client %} # Boilerplate for integrating Django and Vite
      {% vite_asset 'src/reports.jsx' %} # Pulls in React Component
   {% endblock %}
   ```

#### Step 2 - Register the UI route
1. Add a path to `missourai_django/transcription/ui_urls.py`, e.g. `path('<some-name>/', views.<some-name>, name='<some-name>')`.
2. Include a link from existing navigation if desired.
3. **Checkpoint:** `python manage.py runserver` and open `http://localhost:8000/transcription/<some-name>/` - you should see the blank template with the global layout.

#### Step 3 - Build the React entry file
1. Create `frontend/src/<some-name>.jsx` that reads the initial payload, mounts on the matching DOM node, and imports shared helpers:
   ```jsx
   import React from 'react'
   import ReactDOM from 'react-dom/client'
   // Imports utility function for pulling Django CSRF token
   import { getCsrfToken } from './utils/csrf'

   // Pulls initial-data HTML element created in Django template
   function getInitialData() {
     const el = document.getElementById('initial-payload')
     return el ? JSON.parse(el.textContent) : {}
   }

   function ReportsApp() {
     const init = React.useMemo(getInitialData, [])
     // component code goes here
     return <div>Your Wonderful Content</div>
   }

   // Mount your React component at the HTLM element node created in Django template
   const mount = document.getElementById('<some-name>-root')
   if (mount) ReactDOM.createRoot(mount).render(<App />)
   ```
2. Start the Vite dev server (`npm run dev` inside `frontend`) to compile and hot-reload the new entry point.
3. **Checkpoint:** With both Django and Vite running, reload the page and confirm the React component hydrates (inspect DevTools console for any missing mount errors).

#### Step 4 - Provide backend APIs (if needed)
1. Define or update API views/serializers for the new React page in `missourai_django/transcription/api_urls.py` and associated view modules.
2. Ensure the endpoints rely on Django's session authentication so the proxied Vite requests keep working in dev.  See the code below for an illustration of how to leverage Django's CSRF Token.

   ```jsx
   await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': getCsrfToken(),
      },
      credentials: 'include',
      body: JSON.stringify({ name: `Item ${Date.now()}` }),
    })
   ```

3. **Checkpoint:** Call the API directly (e.g. from the browser console: `fetch(init.apiUrls.list).then(r => r.json())`) to verify it returns expected data before wiring it into the React UI.

With these steps, every new page automatically inherits the Django styling, navigation, and CSRF/session handling while keeping the React code focused on page-specific logic.

### Adding React Components to existing Django Pages
Given that Missour.ai was initially built in pure Django, there are a number of "backbone" pages that are written in Django and it is useful to be able to add React components to these pages rather than recreate that existing page in React.  This section outlines the process for doing it

**Overview**
1. Create React Component
2. Add Boilerplate to Existing Django Page's Template
3. Create Django template for your **partial**
4. Create Django view for React template

#### Step 1: Create React Component
This is exactly the same as the process covered in [Step 3 - Build the React entry file](#step-3---build-the-react-entry-file).

#### Step 2: Add Boilerplate to Existing Django Page's Template
Since the Django template for the existing page is now "managing" the React component, you need to add much of the same boilerplate that you included in [Step 1 - Scaffold the Django View and Template](#step-1---scaffold-the-django-view-and-template) to the exisiting Django template as shown in the code below.

The main thing to notice that is *new* for this implementation compared to managing the entire page in React is that you need to create a new `{% block %}` for the React component at the location where you want it to be pulled in within the template that references the template for your partial using an `{% include %}` statement
```html
<!-- Existing loads, extends, etc. -->
{% load django_vite vite_extras %}
{% block content %}
   <!-- Existing elements -->
    {% block <relevant-section-name> %}
        {% include 'transcription/partials/<your-partial-template>.html' %}
    {% endblock %}
{% endblock %}

{% block extra_scripts %}
    {% vite_react_refresh %}
    {% vite_hmr_client %}
    {% vite_asset 'src/<your-react-component>.jsx' %}
{% endblock %}
```

#### Step 3: Create Django template for your **partial**
Given that all of the "management" tasks are handled within the parent file, the contents of this file are very simple.  You just need to create the `<div>` that you referenced within the original react component from earlier in [Step 1](#step-1-create-react-component) and provide the initial payload.  Best practice is to create this within the `templates/transcription/partials` directory for clarity but the main consideration is that it matches what is referenced in the `{% include %}` statement from [Step 2](#step-2-add-boilerplate-to-existing-django-pages-template).

```html
<div id="<id-generated-in-react-component>-root"></div>
{{ initial_payload|json_script:"initial-payload"}}
```

#### Step 4: Create Django view for React template
You can follow the instructions for creating the view from [Step 1](#step-1---scaffold-the-django-view-and-template) of the process for creating an entirely React-based page.

#### Notes
##### Partials
Sometimes, you may need to integrate a react component within an existing Django page, and this section covers some of the key considerations for doing that 

**General Pattern**
1. Partial Template: Place the template for your partial witin `templates/transcription/partials`.  This template should be VERY mininimal and only include a div that your react component will populate and a reference to the `initial_payload`.  This is important because the react component will reach out to the initial component to get values and provides the React component with a connection to the underlying database.
   ```html
   <div id="analyze-audio-page-section-root"></div>
   {{ initial_payload|json_script:"initial-payload"}}
   ```
2. Register Tag: The `{% include 'transcription/partials/<your-partial>.html' %}` pattern that we are using to pull the partial into the parent page (covered later in the section) does not allow for context/data to be pulled into the partial due to the capabilities of `include`.  To deal with this, we registed `inclusion_tag`s that can pass in context.  Examples of this are contained within `missourai_django/transcription/templatetags/transcription_tags.py`, and the general concept is that this is one of the layers of connective tissue between your database and the react component. Ensure that the return value of that function follows the pattern below, as that will allow it to connect to the `{{ initial_payload|json_script:"initial-payload"}}` that you set in the previous step.
   ```python
   # Your logic to create a payload
   return {'initial_payload': payload}
   ```
3. Updating Parent Template: Within the parent template, you will need to first create a `{% block %}` that your partial can integrate into, then call the template tag you registered in the previous step, and finally use `{% include %}` to point to your partial
   ```html
   <form method="POST" enctype="multipart/form-data">
         {% csrf_token %}
         {{ form.as_p }}
         {% block analyze_audio_page_section %}
               {% <template-tag-function> %}
               {% include 'transcription/partials/your-partial-template.html' %}
         {% endblock %}
         <button type="submit">Upload</button>
   </form>
   ```
4. Access Django Data from your React Component: To utilize the data that has been passed from your database through Django to the page within the `initial-payload` element as a JSON, use the pattern below where you define a function that selects the `inital-payload` element and parses the JSON present there and then call that function within the context of `useMemo` to ensure that it only populates once per mount.
   ```javascript
   function getInitialData() {
      const el = document.getElementById("initial-payload");
      return el ? JSON.parse(el.textContent) : {};
   }

   function YourComponent() {
      const init = useMemo(getInitialData, []);
   }

   ```

> *(Special Consideration)* **Passing Data from your Partial to a Form**
> Occasionally, you will need to utilize data captured in your partial to Django via a form to enable some backend computation.  Doing this requires completing two steps: passing the data to your form and then accessing the form data within the view.  
> To pass the data to your form (and thus to the backend), you need to place the `{% block %}` containing your partial within the parent template's <form> tags (i.e. `<form> {% block %} your content {% block %} </form>`).  This partial needs to contain an HTML element with the requisite form data since Django cannot access React's state.  You can achieve this by creating a hidden input tag using the code template below that contains the data from your React partial that you want to pass to the View for processing.
>  ```javascript
>  import React, { useRef, useEffect } from "react";
>  export default function YourComponent() {
>     // variable to hold data to pass to the <input> field
>     const hiddenRef = useRef(null);
>     // Ensure hiddenRef is populated by relevant data from Component
>     useEffect(() => {
>         if (hiddenRef.current) {
>             if (hidden) {
>                 hiddenRef.current.value = JSON.stringify([]);
>             } else {
>                 hiddenRef.current.value = JSON.stringify(Array.from(someVariable));
>             }
>         }
>     })
>     // More logic...
>     // Within your HTML, create a hidden <input> element containing your hiddenRef
>     return (
>        <!-- HTML code -->
>        <input ref={hiddenRef} type="hidden" name="someName" value="[]" />
>        <!-- More HTML code -->
>     )
>  }
>  ```
> To access your your React partial's data within your **view** after submitting the form, you can use the template provided below to access 
>  ```python
>  # Some logic within your Django view...
>  # Extract the stringified JSON data from your hidden <input element>
>  variable_raw = request.POST.get('someName', '[]')
>  try:
>      variable_processed = json.loads(topics_raw)
>  except json.JSONDecodeError:
>      variable_processed = []
>  # Some more logic using the data from your frontend!..
>  ```

### Security Considerations
#### CSRF Tokens
- Case 1: Pure Django
- Case 2: Django with React Partial
- Case 3: Pure React

#### Authentication
- Django Pages/Views:
- Django REST Framework: Requiring Login is set as the default behavior within [setting.py](./missourai_django/missourai_web_app/settings.py) (reference the `REST_FRAMEWORK.DEFAULT_PERMISSIONS_CLASSES` setting).

#### User Data Isolation

### Logging

The production server uses host-installed Netdata for server and container
monitoring. Netdata is intentionally separate from the Django application:
Django stores application/job metrics in its database, while Netdata stores
host-level CPU, memory, disk, network, process, and container telemetry in
Netdata's own metrics database.

#### Netdata Installation

On a new Ubuntu server, run:

```bash
sudo ./server-setup.sh
```

The setup script installs:

- Docker Engine and the Compose v2 plugin
- Netdata Agent
- `apache2-utils` for Nginx basic-auth password files
- `ufw` for host firewall rules

The script also adds the `netdata` user to the `docker` group when both exist
so Netdata can read Docker/container metrics from the host. Membership in the
`docker` group is privileged, so treat Netdata as a trusted host service.

Netdata retention uses the Netdata defaults. No custom retention setting is
applied by this project.

#### Netdata Access

Netdata runs on the droplet host and listens on port `19999`. The public entry
point is through the production Nginx container:

```text
https://missour.ai/netdata/
```

The production `nginx` service includes:

```yaml
extra_hosts:
  - "host.docker.internal:host-gateway"
```

This lets containerized Nginx proxy to Netdata on the host through:

```nginx
proxy_pass http://host.docker.internal:19999/;
```

Do not proxy Netdata to `127.0.0.1:19999` from the Nginx container. Inside the
container, `127.0.0.1` refers to the container itself, not the droplet host.

#### Netdata Basic Auth

Nginx protects `/netdata/` with basic auth using:

```text
/etc/nginx/.htpasswd
```

`server-setup.sh` converges this path conservatively. It preserves a valid,
non-empty password file; regenerates a missing or empty regular file; and
repairs the empty directory Docker may create when the bind-mount source is
missing. It refuses to overwrite a symlink, non-empty directory, special file,
or malformed non-empty file.

To set explicit credentials during setup, or update one user without removing
other users from an existing password file:

```bash
sudo NETDATA_AUTH_USER=your-user NETDATA_AUTH_PASSWORD='your-password' ./server-setup.sh
```

If those environment variables are omitted, the script creates a `netdata` user
with a generated password and writes the generated credentials to:

```text
/root/netdata-basic-auth.txt
```

Read the root-only credential file with:

```bash
sudo cat /root/netdata-basic-auth.txt
```

Run `server-setup.sh` before starting the production Nginx container for the
first time. If Nginx was started first, Docker may create an empty directory at
the missing `.htpasswd` bind-mount path. The setup script repairs that safe
empty-directory case and checks the mount inside a running Nginx container. If
the container still has the stale directory mount, the script fails its final
validation and reports this required command without running it automatically:

```bash
docker compose up -d --force-recreate nginx
```

To rotate the password later:

```bash
sudo htpasswd -bc /etc/nginx/.htpasswd netdata 'new-password'
docker compose restart nginx
```

#### Firewall

Run `sudo CONFIGURE_UFW=true ./server-setup.sh` to enable UFW with this public
access model:

- allow SSH/OpenSSH
- allow HTTP on `80/tcp`
- allow HTTPS on `443/tcp`
- allow Docker bridge addresses to reach Netdata on `19999/tcp`
- deny public access to `19999/tcp`

This keeps Netdata reachable through Nginx at `/netdata/` while avoiding direct
public access to `http://server-ip:19999`.

At the end of each run, the script reports pass, warning, and failure results
for:

- Netdata being enabled and active
- the local Netdata API responding
- the host `.htpasswd` file's contents, ownership, and permissions
- root-only permissions on generated plaintext credentials, when present
- UFW activation, public web rules, and the ordered private-allow/public-deny
  rules for port `19999` when `CONFIGURE_UFW=true`
- the running Nginx container seeing the password file and reaching Netdata

Warnings cover intentionally unverifiable or not-yet-deployed components. A
failed postcondition makes the script exit unsuccessfully after printing the
recommended remediation. Public blocking of port `19999` must still be tested
from a separate machine because a same-host public-IP test can be misleading:

```bash
curl --connect-timeout 5 -I http://SERVER_PUBLIC_IP:19999/
```

If authenticated requests to `/netdata/` return `502 Bad Gateway`, verify the
host service and then test the same upstream from inside Nginx:

```bash
sudo systemctl status netdata --no-pager
curl -fsS http://127.0.0.1:19999/api/v1/info >/dev/null && echo "Netdata local API OK"
docker compose exec -T nginx wget -qO- http://host.docker.internal:19999/api/v1/info >/dev/null && echo "Nginx upstream OK"
docker compose logs --tail=100 nginx
sudo ufw status numbered
```

If the local API succeeds but the Nginx upstream check fails, inspect the
Docker network address and UFW rule order. If the local API fails, inspect
`sudo journalctl -u netdata -n 100 --no-pager`.

Before enabling firewall changes manually, stop one-off diagnostic listeners
such as `iperf3` unless you intentionally want to allow their ports.

#### Experiment Correlation

Use Django's transcription metric tables for application-level timing:

- `TranscriptionJobMetric.started_at`
- `TranscriptionJobMetric.finished_at`
- `TranscriptionChunkMetric.ffmpeg_duration_sec`
- `TranscriptionChunkMetric.openai_duration_sec`

Then inspect the same time window in Netdata to understand host pressure during
that job: CPU, memory, disk I/O, network throughput, process count, and Docker
container usage.


## Usage dashboard demo

Open `/transcription/usage/` after signing in. Personal accounts see their own
charges; accounts with `transcription.view_all_usage` also see user selection,
base costs, pricing periods, and task/model/status filters. All month boundaries
and displayed timestamps are UTC. Expand an event for quantities and identifiers.

To populate the local SQLite database with sample reporting data, run from
`missourai_django`:

```powershell
..\.venv\Scripts\python.exe manage.py seed_usage_demo
```

For the Docker development stack (which mounts the same database):

```sh
docker compose -f docker-compose.dev.yml exec web python manage.py seed_usage_demo
```

The command creates four dedicated accounts: `usage-demo-viewer` (organization
reporting), `usage-demo-alice`, `usage-demo-bob`, and `usage-demo-carol` (personal
reporting). Random passwords are printed only when accounts are first created.
Use `python manage.py changepassword usage-demo-viewer` if a password is lost.
No existing account passwords are changed.

The dataset has 432 events across the current month and two preceding months,
covering transcription, summaries, tagging, all event statuses, and a multiplier
change on the 15th of each month. Model names begin with `usage-demo-`; event
metadata includes `demo: true`. Re-running the command skips existing events.
No provider API calls are made. Synthetic succeeded events intentionally have
charges so totals can be explored; these demo accounts therefore contribute to
organization totals in this local database. Do not use this dataset for invoicing.
The command is limited to the local `db.sqlite3`; preserve a backup before seeding
if you want to restore the previous database, since the ledger is immutable.

Try the viewer account, select different months and users, filter on
`usage-demo-summary`, expand event details, and paginate. Then sign in as Alice
to compare the personal view. Select an older unseeded month for the empty state.

## YouTube transcripts

The **YouTube Transcript** navigation entry accepts individual public YouTube
videos and available, completed livestream archives up to eight hours long.
Users must confirm authorization to process the content. Playlists, active or
upcoming streams, private/account-restricted videos, and age-restricted videos
are rejected. The application does not use YouTube accounts or the Data API.

`TranscriptionManager` orchestrates metadata, original English captions, and
audio fallback through focused helpers in `transcription_utils`. Creator captions
are tried before automatic captions; machine-translated tracks are excluded.
JSON3 caption timing and append events are normalized into plain text. Empty,
malformed, or inaccessible English captions trigger audio fallback. Caption gaps
over five minutes produce visible warnings, since gaps can represent recesses;
they do not automatically trigger paid transcription. These heuristics require
calibration on representative hearings and cannot establish complete speech
coverage without examining audio.

Audio-only downloads converge on the same FFmpeg normalization, chunk extraction,
and transcription implementation as uploaded media. YouTube audio requires a
model that reports detected input languages: `gpt-transcribe` (the default), or
`whisper-1` with verbose output. Each chunk must report English; missing/uncertain
language or any reported non-English language causes rejection before delivery.
No translation endpoint or forced-English language hint is used. Language
detection remains model-based and needs mixed-language/live-worker validation.
`MODEL_ENV=dev` simulates speech-to-text and intentionally skips language validation.

Views own authorization, ownership, deduplication, and enqueueing. Celery tasks
own durable delivery, billing, progress persistence, and optional tagging. Retrieval
uses short-lived subprocesses to enforce hard timeouts; downloads, normalized
audio, and chunks are cleaned up on normal success/failure. Retrieval retry limits
apply before speech-to-text. Whole paid jobs are never automatically restarted.
Source subprocesses use canonical video URLs and the YouTube extractor; caption
requests restrict HTTPS endpoints, redirects, and resolved addresses.

Deduplication is per user/video ID, with a database uniqueness constraint. Repeat
submissions reuse an active job or saved transcript. Additional topics tag saved
text asynchronously and skip existing tags through the existing tagging manager.
An active tagging job is reused; select further topics after it completes. Failed
source processing requires explicit retry; the retry button preserves the original
selected topics that still exist. A worker killed mid-job retains its durable claim;
review provider/usage evidence before manually resolving that job. This preserves
the existing no-blind-retry policy around paid requests.

### Browser tests for transcription and billing

From the repo root on Ubuntu, use Docker Compose v2 to test this checkout
before deploying the app. The first run builds Chromium and the application
image. Run one suite at a time on a small droplet.

```bash
bash scripts/test-billing.sh
```

The nine regression cases use provider fixtures, a real browser, RabbitMQ,
a Celery solo worker, FFmpeg, Django and the built frontend. They test the
free path, metadata blocking, deduplication, generated captions, delivery
timing, two failure paths, asynchronous reconciliation, a WAV upload and
an administrator changing the multiplier. Deliberate failures produce
worker error logs. Check the Playwright summary and command exit code.
The script uses a separate Compose project, no published ports, a temporary
database with seeded pricing, and no production mounts. It removes the test
containers and their volumes on exit. Build images remain cached.

To test the server's real outbound connection, use a public English video
you are authorized to process. Pass its 11-character ID. For example:

```bash
bash scripts/test-billing.sh --live R9uABTqAKAE
```

This separate test reads `SUPADATA_API` and `YOUTUBE_DATA_API_KEY` from
`.env` and `.env.prod`. It may spend real credits for the full video if
Supadata generates a transcript. Use a short clip to limit cost. No real
OpenAI requests run. The test reports free captions, confirmed Supadata
usage or a charge held for reconciliation. It resubmits the same URL to
verify reuse. A free result does not exercise the live Supadata service.
The test cannot confirm dashboard credits for asynchronous jobs. All test
records disappear when the suite exits. It does not exercise production
accounts, production pricing, nginx or TLS.

Local development without Docker uses the same regression cases with
Celery's memory transport. Install the project's Poetry and frontend
dependencies, FFmpeg and Chromium, then run these commands in `frontend`.

```sh
npx playwright install chromium
npm run test:billing
```

### Supadata transcription pricing

Free direct English captions take priority and create no paid usage.
With `SUPADATA_API` set, eligible YouTube jobs without usable direct captions
use one Supadata `mode=auto` request for an existing track or AI transcription. Only English results are
delivered. The worker never retries submission or starts paid OpenAI audio after
a Supadata error. Previously saved transcripts are reused. Without this key,
direct captions remain free and the original audio fallback applies. Uploaded
files always retain their existing duration pricing. Tagging and summary charges
remain separate.

Rebuild web and celery-worker. Apply migration `0026_supadata_credit_pricing`
before starting new jobs. The migration seeds the Supadata model
`supadata-youtube` with USD 0.0056666667 per credit ($17 / 3,000) and copies
the current OpenAI transcription multiplier once (default 4 if unavailable).
Use Pricing administration to supersede either the model rate or the
Transcription task multiplier for this model independently. Each request
snapshots both values before submission. A delivered transcript costs
confirmed credits ? rate per credit ? multiplier. The provider normally counts
one credit for native captions and two credits per generated minute.
This is an allocation of plan costs, not a reconciliation of the subscription invoice.

The worker uses the synchronous `x-billable-requests` header. A 202 response
provides an estimate only. The worker polls the existing job and ignores
zero-credit poll headers. For an estimate or missing credit count, the
transcript remains available and billing stays in reconciliation. In Usage,
look up the transcription attempt and provider request ID. Check final credits
in the Supadata dashboard, then run the following with the verified values
(example attempt 123 and 12 credits).

```sh
docker compose exec celery-worker /app/.venv/bin/python manage.py reconcile_transcription_billing --attempt-id 123 --supadata-credits 12
```

This does not call Supadata again. Failed delivery never charges the customer.
Supadata can still consume credits on failed requests or worker timeouts.
Check the provider dashboard before retrying an interrupted job.

If yt-dlp cannot retrieve metadata,
set `YOUTUBE_DATA_API_KEY` alongside `SUPADATA_API` to use the YouTube Data API
v3 videos.list endpoint instead of the watch page. Enable that API in Google Cloud
and restrict the key to it and the production worker's outbound IP. Recreate
celery-worker after changing its environment. No Google login or OAuth is required.
API errors stop processing before spending Supadata credits.

Without a Data API key, the worker checks the public watch page for the video ID, title, duration, rating,
visibility indicators and livestream status. A missing or blocked page can prevent
fallback. Explicitly restricted videos are rejected.

To exercise the fallback in a test database, set `RUN_YOUTUBE_LIVE_TESTS=1`
and `RUN_SUPADATA_LIVE_TESTS=1` and run
`python manage.py test transcription.tests.test_youtube_live_delivery.LiveDeliveryBillingTests.test_live_supadata_delivery_after_block`.
This simulates only the initial extraction block, uses real public metadata and
Supadata credits, and mocks OpenAI. Set `YOUTUBE_LIVE_CAPTION_URL` to override
the default public test video.

YouTube ingestion requires migration `0024_youtube_sources`, a rebuilt worker image,
and the existing Celery queue/worker. The Docker image includes Deno and the locked
`yt-dlp[default]`/EJS dependencies. Local Python-only development also needs a
supported Deno runtime on PATH for full YouTube extraction. Keep yt-dlp and EJS
versions aligned when updating; YouTube retrieval may change independently of
application releases.

Configuration defaults (seconds and bytes unless indicated):

| Setting | Default |
| --- | --- |
| `YOUTUBE_MAX_DURATION_SECONDS` | 28800 (eight hours) |
| `YOUTUBE_MAX_DOWNLOAD_BYTES` | 2147483648 (2 GiB of compressed audio) |
| `YOUTUBE_SOCKET_TIMEOUT_SECONDS` | 20 |
| `YOUTUBE_RETRIEVAL_TIMEOUT_SECONDS` | 90 per metadata/caption attempt |
| `YOUTUBE_DOWNLOAD_TIMEOUT_SECONDS` | 1800 per download attempt |
| `YOUTUBE_MEDIA_TIMEOUT_SECONDS` | 1800 per FFmpeg/ffprobe operation |
| `YOUTUBE_RETRIEVAL_ATTEMPTS` | 2; bounded to 1–3 |
| `YOUTUBE_CAPTION_GAP_SECONDS` | 300 |

`TRANSCRIPTION_MAX_CONCURRENT_CHUNKS` remains the shared audio concurrency control.
An eight-hour normalized WAV consumes about 922 MB in addition to the compressed
source and active chunks. Validate available temporary disk space and cleanup
with a long archived hearing from the deployed worker. Netdata can help observe
CPU, memory, disk activity, and simultaneous jobs during that test. Local caption
and short-download success does not establish production-network retrieval.

## ML Environment
To use the ML Experiments environment, do the following
1. Go into the `ml_env` directory.
2. Run `poetry shell` to activate the environment
3. Within the activated environment run `poetry run jupyter notebook` to execute the Jupyter server.
4. Install additional packages within the poetry shell (e.g. `langchain`)
