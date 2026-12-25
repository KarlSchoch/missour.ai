# missour.ai

Has separate environments for ML Experiments and Web Application. Changes in ML experiments do not affect the production web app environment.

- The ML environment is pinned to Python 3.11.6 via Pyenv and Poetry.
- The web application runs on Python 3.12 inside Docker images.

## Prerequisites

Make sure you have the following tools installed:

- Docker
- Node.js (for running the Vite dev server)
- Poetry: For managing the ML Environment

Get OpenAI API Key and store in `.env` file as `OPENAI_API_KEY` (ensure that this is in your `.gitignore`!)

## Web Application

- [Transcription sources and delivery diagram](planning/TranscriptionBillingCurrentFlow.md)
- [Billing records and reconciliation](planning/TranscriptionBillingImplementationNotes.md)
- [Pricing administration, deployment and startup recovery](planning/PricingAdministrationOperations.md)
- [Billing regression and live YouTube tests](planning/YouTubeLiveTests.md)
- [Frontend implementation and layout tests](planning/FrontendImplementationGuide.md)

The web application combines a Django backend that exposes APIs and serves the HTML shell with a React frontend built with Vite. Django runs inside a container, while Vite handles hot-reload and asset delivery during development.

### Server Setup
1) Clone the repo on the server:
   - `git clone https://github.com/KarlSchoch/missour.ai.git`
   - `cd missour.ai`
2) On a new Ubuntu 24.04 LTS server, run the setup script. This installs Docker, Netdata, basic-auth tooling, and UFW firewall rules. Reference the [Logging and Monitoring section of the README](#logging) for Netdata access and security details.
   - `chmod +x server-setup.sh`
   - `sudo CONFIGURE_UFW=true ./server-setup.sh`
   - Optional [restricted troubleshooting access](#restricted-troubleshooting-access) can be configured separately.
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
   - `MODEL_ENV=dev` simulates OpenAI calls. YouTube retrieval can still use Google quota and Supadata credits. Set `SUPADATA_API=` in `.env.dev` to disable inherited Supadata credentials.
   - Recreate the containers after changing either environment file by adding `--force-recreate` to the `docker compose up` command.
2) Start dev stack with hot reload (Django + Vite):  
   `docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build`  
   - Binds the whole repo into the container for live code/template changes.  
   - Runs Django `runserver` on 8000 and Vite dev server on 5173.  
   - `DJANGO_VITE_DEV=true` ensures HMR; APIs are proxied via the dev server.
3) Stop with `docker compose -f docker-compose.yml -f docker-compose.dev.yml down`. The host database and media files persist.
4) Dependencies and volumes (dev):
   - Python deps (`pyproject.toml`/`poetry.lock`): restart the dev container; the dev entrypoint runs `poetry install` on startup. If the venv gets stale, remove the `venv` volume.
   - System deps or Dockerfile changes: rebuild with `docker compose -f docker-compose.dev.yml up --build`.
   - Frontend deps (`frontend/package.json`): run `docker compose -f docker-compose.dev.yml run --rm frontend npm install`. If you see Rollup optional-deps errors, remove `frontend/node_modules` on the host before reinstalling.

**Production**
- Create `.env` from `.env.example` for secrets and host-specific values, and create `.env.prod` from `.env.prod.example` for production runtime and model settings.
- Set `SUPADATA_API` in `.env` to enable paid YouTube fallback. Set `YOUTUBE_DATA_API_KEY` for alternate eligibility checks when the worker cannot fetch direct metadata. If restricting the Google key by IP, use the worker's public outbound address. Keep credentials out of Git.
- Check existing `.env.prod` overrides. The defaults are `TRANSCRIPTION_MODEL=gpt-transcribe`, `SUMMARY_MODEL=gpt-6-luna` and `TAGGING_MODEL=gpt-6-luna`.
- After migrations run, assign users who need organization-wide usage access to the `Usage Viewers` Django group. Assign users who maintain model and task pricing to `Usage Pricing Managers`. These groups are intentionally independent; superusers receive both permissions through Django automatically.
- Build and run the app behind Nginx (HTTPS, clean URLs):  
  `docker compose up -d --build`
  - Web runs migrations and `validate_usage_pricing` before serving requests. The worker waits for web health. Check `docker compose ps` and `docker compose logs --tail=100 web celery-worker`.
  - If startup stops after migration 0026 with Luna pricing missing, follow the [migration 0027 recovery steps](planning/PricingAdministrationOperations.md) before changing database records.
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

Allow active jobs to finish before recreating workers. `MODEL_ENV=dev` simulates OpenAI audio calls. `MODEL_ENV=test` and `prod` make real calls for the other chunks and can incur provider costs even when the overall attempt is nonbillable.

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

The diagram covers transcript content. The [billing lifecycle](planning/TranscriptionBillingImplementationNotes.md) explains how background jobs, attempts and usage events relate to each transcript.

```mermaid
   classDiagram
   class Transcript {
      +id: AutoField (PK)
      +name: CharField(255)
      +transcript_text: TextField(default="")
      +source_type: CharField
      +source_url: URLField
      +source_status: CharField
      +source_duration_seconds: FloatField
      +source_warnings: JSONField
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
- **Model environment** controls OpenAI calls. `dev` simulates them, while `test` and `prod` use real providers. Supadata is enabled separately through `SUPADATA_API`. Keep runtime model selections aligned with [effective pricing](planning/PricingAdministrationOperations.md).
- **Celery separates long-running work from page requests.** Django queues work through RabbitMQ using `CELERY_BROKER_URL`, and Celery stores task state/results in the Django database because `CELERY_RESULT_BACKEND = "django-db"` and `django_celery_results` is installed.

### Long Running Tasks

Django creates a transcript, background job and billing attempt for new
transcription work. RabbitMQ delivers the task to Celery. The worker
processes the source and saves the transcript before any customer charge.
The [flow diagrams](planning/TranscriptionBillingCurrentFlow.md) cover
free captions, billed audio, asynchronous credits and failed saves.

| Task | Responsibility |
| --- | --- |
| `transcribe_uploaded_audio` | Read shared media and transcribe audio chunks. |
| `transcribe_youtube` | Verify eligibility, retrieve captions or process the fallback, then deliver text. |
| `tag_saved_transcript` | Apply additional topics to existing text without a new transcription. |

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

#### Dispatching a task

Assign the Celery task ID when creating the `BackgroundJob`. Pass that same
ID to `apply_async(task_id=...)` so the status API can look up the result.
When creating records inside a transaction, use `transaction.on_commit`
to dispatch after the worker can read them. See `submit_youtube` in
[views.py](missourai_django/transcription/views.py) for the submission pattern.

#### Tracking failures

Use the job ID and Celery task ID to correlate the notification with worker
logs. Check the billing attempt and usage events before retrying interrupted
work. A delivered transcript can still be awaiting final credits. Follow the
[reconciliation procedure](planning/TranscriptionBillingImplementationNotes.md)
to resolve the existing attempt without submitting another paid request.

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

#### Restricted troubleshooting access

Use a dedicated Ed25519 key for the agent. Keep your administrator credentials
out of the agent's environment. Anyone with another login or access to an
administrator's SSH agent can still use those privileges independently.

On the laptop, generate a fresh key once and copy **only the public file**
to the server using your existing administrator connection. Replace HOST
with your server and verify its SSH fingerprint before connecting.

```sh
ssh-keygen -t ed25519 -f ~/.ssh/missourai_diag
scp ~/.ssh/missourai_diag.pub root@HOST:/root/missourai_diag.pub
```

On the Ubuntu server, run from a trusted checkout as root with OpenSSH
and Docker Engine running. Use `docker compose ls` to confirm the production
project name. Replace `missourai` below if the deployed project differs.
The diagnostics-only mode leaves running services and the firewall alone.

```bash
DIAGNOSTICS_ACCESS=enabled DIAGNOSTICS_PROJECT=missourai \
  DIAGNOSTICS_PUBLIC_KEY="$(cat /root/missourai_diag.pub)" \
  bash server-setup.sh --diagnostics-only
```

The same environment variables work during full setup. Omitting them from
full setup preserves existing access. Enabling without `DIAGNOSTICS_PROJECT`
selects only status and YouTube and removes any previous helper permission.
Rerun with the project set after dependency, worker or runner changes.
Supplying a different key replaces the previous one.
The account has a locked password, a dedicated group and a root-owned
login program. The managed key disables forwarding, PTYs and user startup
scripts. Only seven exact commands on a root-owned helper are permitted by
sudo when a project is set. The account receives no Docker group membership,
general shell or application credentials.

From the laptop, replace VIDEO_ID with the 11-character
ID of a public video you are authorized to check.

```sh
ssh -T -o IdentitiesOnly=yes -i ~/.ssh/missourai_diag missourai-diag@HOST status
ssh -T -o IdentitiesOnly=yes -i ~/.ssh/missourai_diag missourai-diag@HOST youtube VIDEO_ID
ssh -T -o IdentitiesOnly=yes -i ~/.ssh/missourai_diag missourai-diag@HOST logs web
ssh -T -o IdentitiesOnly=yes -i ~/.ssh/missourai_diag missourai-diag@HOST logs celery-worker
ssh -T -o IdentitiesOnly=yes -i ~/.ssh/missourai_diag missourai-diag@HOST logs nginx
```

`status` reports uptime, root disk usage and Docker and Netdata service
states. `youtube` runs the project's metadata worker from the host with a
45-second deadline and one probe at a time. It reports likely sign-in,
bot or rate-limit errors without returning upstream URLs. It uses an
isolated Python environment and the host's available runtimes, which can
differ from the deployed container. Success does not verify captions,
audio or [paid fallback behavior](planning/YouTubeLiveTests.md).

For a reported bug, start with the approximate UTC time, action and job ID
if available. Each log command reads up to the last 500 Docker lines per
running service container within 24 hours. It returns selected failure
categories, timestamps, numeric job and billing references, application
stack locations, exception classes and HTTP failures. Free text, request
URLs, user names and raw tracebacks are omitted. Empty output cannot rule
out a failure. Nginx begins emitting method, status and elapsed time for
HTTPS 4xx/5xx responses after the updated configuration is loaded during
deployment. The existing detailed access file stays private.

##### Test local changes on the server

From the laptop checkout, use Python 3, Git and OpenSSH. The client sends
the current contents of tracked source files, including unstaged edits.
Stage new files with `git add` or mark them with `git add -N` first.
Review changes for secrets before sending. No commit, push, remote Git
credential or production working-tree change is required.

```sh
python scripts/remote-test.py HOST django
python scripts/remote-test.py HOST django --label transcription.tests.test_youtube
python scripts/remote-test.py HOST frontend
python scripts/remote-test.py HOST billing
python scripts/remote-test.py HOST ui
```

The client streams a fresh snapshot of frontend, Django, fixtures, test
servers and manifests into a disposable container. Test output and exit
status return over SSH. Billing uses the in-memory broker and mocked
providers. UI checks desktop and mobile behavior and geometry, skipping
the gitignored screenshot baselines. Run visual comparisons locally.

The administrator builds the dependency image from the trusted manifests.
The helper uses the host Docker daemon with a fixed image and arguments.
Uploaded code executes as UID 10001 with no network beyond loopback, host
mounts, privileged capabilities or Docker socket. Its writable workspace
is temporary. One test runs at a time with a 15-minute deadline, one CPU,
1.5 GiB RAM and 256 processes. Budget spare RAM and disk for the initial
image build, which runs outside those limits. Containers share the host
kernel. Use a separate machine for untrusted contributions. The live
YouTube probe uses the last administrator-installed worker, so uploaded
changes cannot initiate external requests.

To revoke new logins, run the following as root. Existing commands can finish.

```bash
DIAGNOSTICS_ACCESS=disabled bash server-setup.sh --diagnostics-only
```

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

Open **Ingest Artifact**, choose **YouTube URL** and confirm authorization.
The [submission view](./missourai_django/transcription/views.py) accepts
individual public videos and completed livestream archives up to eight hours.
Playlists, active or upcoming streams, private, age-restricted and other
account-restricted videos are excluded.

1. The worker checks metadata with yt-dlp. If extraction is blocked and
   Supadata is enabled, it checks eligibility with the YouTube Data API
   (`YOUTUBE_DATA_API_KEY`) or the public watch page when no key is set.
   Explicit restrictions or unverifiable eligibility stop processing.
   A successful standalone Supadata request does not establish eligibility.
2. The worker prefers free English creator captions, then automatic captions.
   It skips translated tracks, normalizes JSON3 events and warns about gaps
   over five minutes. A gap alone does not trigger a paid request.
3. With no usable direct captions, a configured Supadata integration requests
   English text in `auto` mode. The worker polls asynchronous jobs and stops
   on provider failure to avoid a second paid transcription.
4. With Supadata disabled and direct metadata verified, missing captions
   trigger audio download. FFmpeg and chunk processing are shared with uploads.
   Each real YouTube audio chunk must report English. Development simulation
   skips this check.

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

Run `bash scripts/test-billing.sh` from the repository root for nine Playwright
cases with real RabbitMQ and controlled providers. This suite runs separately
from `scripts/test-all.ps1`. For a live check, use an authorized short video
with `bash scripts/test-billing.sh --live VIDEO_ID`. **Each live run can spend
Supadata credits and Google quota.** See the [test guide](planning/YouTubeLiveTests.md)
for prerequisites and how to interpret the result.

### Supadata transcription pricing

Uploads and YouTube use the same transcription task. Direct captions are
free. Audio uses submitted duration times the OpenAI rate and multiplier.
Supadata uses confirmed credits times the effective credit price and
multiplier. The seeded price is $17 / 3,000 credits. Budget one credit for
existing captions or two per minute for generation. Estimates never finalize
a charge. See [billing examples and recovery](planning/TranscriptionBillingImplementationNotes.md).

### YouTube runtime settings

The Docker image includes Deno and the locked `yt-dlp[default]`/EJS
dependencies. For local extraction, put a supported Deno runtime on PATH.

Configuration defaults (seconds and bytes unless indicated):

| Setting | Default |
| --- | --- |
| `YOUTUBE_MAX_DURATION_SECONDS` | 28800 (eight hours) |
| `YOUTUBE_MAX_DOWNLOAD_BYTES` | 2147483648 (2 GiB of compressed audio) |
| `YOUTUBE_SOCKET_TIMEOUT_SECONDS` | 20 |
| `YOUTUBE_RETRIEVAL_TIMEOUT_SECONDS` | 90 per metadata/caption attempt |
| `YOUTUBE_DOWNLOAD_TIMEOUT_SECONDS` | 1800 per audio download attempt or Supadata subprocess |
| `YOUTUBE_MEDIA_TIMEOUT_SECONDS` | 1800 per FFmpeg/ffprobe operation |
| `YOUTUBE_RETRIEVAL_ATTEMPTS` | 2 for direct retrieval only, bounded to 1–3 |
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
