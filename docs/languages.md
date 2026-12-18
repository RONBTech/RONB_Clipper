# Languages and speech models

RONB Clips writes down what is said in a video on your own computer. The sound is never sent anywhere, unless you
choose [ElevenLabs](#using-elevenlabs) for a video.

| What | Speech model | Languages |
|---|---|---|
| Videos and uploads | NepTrans v4: accurate. Downloads once, with your first video (about 1.6 GB) | English and Nepali |
| Live streams | Parakeet: fast enough to keep up. Built in | English only |
| Other languages | [A model of your own](#adding-a-model-for-hindi-or-another-language) | Whatever it knows |
| Any language, online | [ElevenLabs](#using-elevenlabs) (Scribe). Nothing to download | About 90 languages |

Captions are in English for English, and in Roman letters for Nepali, Hindi and Urdu ("ek microsecond matra galti
bhayo"). Other languages are translated into English by your AI service.

If the accurate model cannot be downloaded, English videos are written down by the fast one, so you still get clips.

## Choosing the language

- **For one video:** the language list next to **Upload video**.
- **For all videos:** **Settings, Speech, Your videos are usually in**.
- **English or Nepali (work it out)** listens to a little of each video and decides.

English words mixed into Nepali are written as English words.

## How long does a 10 minute video take?

| Where it runs | English | Nepali |
|---|---|---|
| An NVIDIA graphics card with 4 GB | About 2 minutes | About 3 minutes |
| A processor with 6 cores | About 7 minutes | About 20 minutes |

It needs about 3 GB of free memory. To use an NVIDIA card, run `python scripts/setup_gpu_speech.py` once (RONB Clips run
from source, Windows or Linux).

## Using ElevenLabs

For a language you have no model for, or a computer too slow for one, ElevenLabs writes the words online.

1. Make an API key at elevenlabs.io (Developers, API keys). It only needs the speech to text permission.
2. Open **Settings, Speech**, paste it under **ElevenLabs** and press **Save key**. (Or set `RONBCLIPS_ELEVENLABS_KEY` in `.env`.)
3. When you add a video, choose **Any language · ElevenLabs (online)** next to **Add video file**.

The sound of that video is sent to ElevenLabs, and your ElevenLabs account pays for it. Nothing is sent for videos
where you pick another language. The language is worked out by ElevenLabs as it listens, and Hindi, Urdu and Nepali
captions are written in Roman letters as usual. Live streams still use the built-in English model. The key is kept
in `elevenlabs.json` in the data folder, readable only by you; **Remove key** deletes it.

## Adding a model for Hindi or another language

1. Open **Settings, Speech** and go to **Other languages**.
2. Choose the language.
3. Choose a model:

   | Press | Size | Good for |
   |---|---|---|
   | **Small** | 0.5 GB | A slow computer. Makes more mistakes |
   | **Medium** | 1.5 GB | More accurate, slower |
   | **Large turbo** | 1.6 GB | The best balance, if you have 8 GB of memory or more |

   These three work for every language in the list. For one made for your language, search
   [Hugging Face](https://huggingface.co/models?search=faster-whisper) for "faster-whisper" and the language, and paste the name from the top of its page
   (it looks like `owner/model-name`).
4. Press **Add**. It downloads once, and carries on from where it stopped if your internet drops.
5. Add a video and choose the language.

Check the licence on the model's page before using it commercially: each model has its own.

### Using a model that is in another format

RONB Clips needs a Whisper model in the **faster-whisper (CTranslate2)** format: a folder with `model.bin`, `config.json`
and `vocabulary.json`. Any other Whisper model on Hugging Face can be turned into one:

```bash
pip install ctranslate2 transformers[torch]
```

```bash
ct2-transformers-converter --model owner/model-name --output_dir my-model --quantization int8
```

Then paste the full path of the `my-model` folder as the model in **Settings, Speech**.

## The built-in model

English and Nepali use [NepTrans v4](https://huggingface.co/DontHash/neptrans-v4-ct2) by DontHash, a Whisper large-v3 model trained further on Nepali, labelled
Apache 2.0. RONB Clips always downloads the same exact version and checks that it arrived unchanged. Its page does not say
where most of its training recordings came from: if you sell clips made with it, ask its author about that first.
