# Transcription delivery and billing

A customer charge requires a saved transcript and confirmed usage. Delivery is
the database commit that saves the text and marks the attempt delivered. A
provider response, notification or page view alone cannot trigger billing.

## Choosing a source

```mermaid
flowchart TD
    Submit["Ingest Artifact"] --> Kind{"Source?"}
    Kind -->|File| Upload["Queue upload and claim billing attempt"]
    Upload --> Audio["Normalize audio and transcribe chunks with OpenAI"]
    Kind -->|YouTube URL| Duplicate{"Existing transcript for this user and video?"}
    Duplicate -->|Ready or active| Reuse["Reuse transcript or job without new transcription"]
    Duplicate -->|Failed| Retry["Require explicit retry"]
    Duplicate -->|New| Job["Queue video and claim billing attempt"]
    Retry --> Job
    Job --> Meta{"Direct metadata available?"}
    Meta -->|Yes| Check{"Eligible and within duration limit?"}
    Meta -->|Explicit restriction| Fail["Stop without a customer charge"]
    Meta -->|Extraction blocked| Config{"Supadata configured?"}
    Config -->|No| Fail
    Config -->|Yes| Alternate["YouTube Data API if keyed, otherwise public watch page"]
    Alternate --> Check
    Check -->|No or unknown| Fail
    Check -->|Yes| Tracks{"Usable direct English captions?"}
    Tracks -->|Yes| Free["Creator first, then automatic captions"]
    Tracks -->|No| Provider{"Supadata configured?"}
    Provider -->|No| Download["Download audio and verify English during transcription"]
    Download --> Audio
    Provider -->|Yes| Auto["Submit once in auto mode and poll if needed"]
    Auto -->|Usable English result| Credits["Record credit evidence"]
    Auto -->|Failure| Fail
    Free --> Save["Save complete transcript"]
    Credits --> Save
    Audio -->|All required ranges available| Save
    Audio -->|Unrecoverable failure| Fail
    Save -->|Write fails| Fail
```

The alternate metadata lookup supplies eligibility data only. It does not
supply direct caption track URLs. When that route succeeds the worker uses
Supadata. A failed Supadata request ends the attempt without starting paid
OpenAI audio processing.

## Charging after delivery

```mermaid
flowchart TD
    Delivered["Text saved and attempt delivered"] --> Path{"Usage evidence?"}
    Path -->|Direct captions| Free["Finalize with no transcription usage event"]
    Path -->|Confirmed Supadata credits| Credit["Credits times captured rate per credit"]
    Path -->|OpenAI audio| Duration["Submitted seconds divided by 60 times rate per minute"]
    Credit --> Bill["Apply each event's captured multiplier"]
    Duration --> Bill
    Bill --> Commit{"All eligible charges finalized together?"}
    Commit -->|Yes| Totals["Usage dashboard includes succeeded events"]
    Commit -->|No| Hold["Keep transcript available and hold charges"]
    Path -->|Estimate or missing evidence| Hold
    Hold --> Verify["Review attempt and confirm missing usage"]
    Verify -->|Evidence complete| Bill
```

Selected topics can trigger separately billed tagging after delivery.
Summaries are separate requests. A tagging failure leaves the delivered
transcript and its valid charge intact.

- [Attempt states and operator recovery](TranscriptionBillingImplementationNotes.md)
- [Rates, multipliers and deployment](PricingAdministrationOperations.md)
- [Browser and provider tests](YouTubeLiveTests.md)
