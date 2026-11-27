from zoneinfo import ZoneInfo
import llm
from dotenv import load_dotenv
import os
import sys
import requests
import random
import logging
from dataclasses import dataclass
from typing import Optional, Dict, Any
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError, PartialCredentialsError

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# suppress the INFO level logs from botocore
logging.getLogger('botocore').setLevel(logging.WARNING)

# Expo configuration
EXPO_PUSH_ENDPOINT = "https://exp.host/--/api/v2/push/send"

load_dotenv(override=True)

# Access the token
expo_push_token = os.getenv('EXPO_PUSH_TOKENS')

# DynamoDB Table Name
DYNAMODB_TABLE = "MedelLogs2"

MASTER_PROMPT = (
    "Teed has just tapped a button on his phone because his mind is anxious or stressed. "
    "Send him a short piece of sage advice that helps him see his situation more calmly. "
    "He will read it as a notification.\n"
    "Rules:\n"
    "- Offer an idea, not an exercise. No breathing, no body scans, no 'notice your feet', no grounding or mindfulness techniques, no instructions to look around the room.\n"
    "- Build the message around the single idea given below. Explain it plainly and show how it applies to an anxious moment like this one.\n"
    "- Clarity over cleverness: plain, warm English and short sentences. No riddles or metaphors he has to decode.\n"
    "- Speak to him directly as 'you'. You don't know what is worrying him, so don't guess, and don't describe physical sensations he might be having.\n"
    "- You may name the thinker or tradition behind the idea. If a quote is supplied below, you may use it word for word, in quotation marks and introduced by name "
    "(e.g. As Seneca put it, \"...\"), woven into the message rather than tacked on at the end. "
    "Never quote anyone else or invent wording for them: otherwise, put the idea in your own words.\n"
    "- Every sentence should add something. Don't restate the idea at the end; finish on a fresh, memorable line. Don't tell him to 'carry' or 'hold' it.\n"
    "- Don't mention his phone, the button or this message.\n"
    "- 40 to 80 words. Plain text only: no markdown, lists, headings, greetings or sign-off.\n"
    "- The notification preview shows only the first 50 characters, so open with a short sentence that works on its own.\n"
    "- Avoid stock phrases ('take a deep breath', 'you've got this', 'everything happens for a reason', 'this too shall pass', 'hold it lightly').\n"
    "- Output only the message text.\n"
)

# The theme is fixed (calming an anxious mind); variety comes from a random voice x idea.
# Short label (shown in the app's toast) -> full description (sent to the model)
voices = {
    "friend": "a calm, steady friend who has been through worse and came out fine",
    "stoic mentor": "a Stoic mentor speaking in plain modern English",
    "grandparent": "a kind grandparent with a dry sense of humour",
    "old teacher": "an old philosophy teacher who is gentle and unhurried",
    "zen teacher": "a Zen teacher with a light touch and a sense of humour",
    "walking companion": "a wise companion on a long walk",
    "future Teed": "Teed himself a few years from now, who knows this moment passed (keep it vague, no specific events)",
}

# Mostly the Western rationalist tradition, with a good share of Buddhist and Daoist thought.
# Quotes are only included where the wording and source are reliable; the prompt tells the
# model not to quote anything else, so it can't invent or misattribute lines.
ideas = [
    # Western: Stoics
    {"label": "Epictetus on control", "idea": "Epictetus: some things are up to us and most aren't. Peace comes from putting effort only into what is."},
    {"label": "Epictetus on judgements", "idea": "Epictetus: it is our judgements about events, not the events themselves, that disturb us.",
     "quote": "Men are disturbed not by things, but by the principles and notions which they form concerning things. (Epictetus, Enchiridion, tr. Elizabeth Carter)"},
    {"label": "Seneca on fear", "idea": "Seneca: the thing we fear is usually smaller than the fear of it.",
     "quote": "There are more things, Lucilius, likely to frighten us than there are to crush us; we suffer more often in imagination than in reality. (Seneca, Letters to Lucilius, 13)"},
    {"label": "Marcus on the present", "idea": "Marcus Aurelius: you never have to bear the whole future at once, only the present moment, and that is always bearable."},
    {"label": "Marcus on change", "idea": "Marcus Aurelius: everything we see is changing and soon gone. The things that loom large today are passing too."},
    # Western: later thinkers
    {"label": "Epicurus", "idea": "Epicurus: what we truly need is simple and easy to get, and what is terrible is usually easier to endure than it looks."},
    {"label": "Montaigne", "idea": "Montaigne: fearing suffering in advance is already suffering, so worry makes you pay twice.",
     "quote": "He who fears he shall suffer, already suffers what he fears. (Montaigne, Essays, 'Of Experience', tr. Charles Cotton)"},
    {"label": "Spinoza", "idea": "Spinoza: an emotion loses its grip once we understand it clearly. Seeing exactly what is happening is itself calming.",
     "quote": "An emotion, which is a passion, ceases to be a passion, as soon as we form a clear and distinct idea thereof. (Spinoza, Ethics, Part V, tr. R. H. M. Elwes)"},
    {"label": "Pascal", "idea": "Pascal: much of our unhappiness comes from being unable to sit still. Nothing has to be done this minute.",
     "quote": "All the unhappiness of men arises from one single fact, that they cannot stay quietly in their own chamber. (Pascal, Pensees, tr. W. F. Trotter)"},
    {"label": "Russell on worry", "idea": "Bertrand Russell's cure for worry: look squarely at the worst that could realistically happen, accept that you would survive it, and the worry loses most of its power."},
    {"label": "Frankl", "idea": "Viktor Frankl: even when circumstances aren't ours to choose, our attitude to them always is.",
     "quote": "Everything can be taken from a man but one thing: the last of the human freedoms, to choose one's attitude in any given set of circumstances, to choose one's own way. (Viktor Frankl, Man's Search for Meaning)"},
    {"label": "Hamlet on thinking", "idea": "Shakespeare's Hamlet: 'good' and 'bad' are verdicts the mind adds, not facts we find. Hamlet calls Denmark a prison while his friends see no such thing: same place, different thinking. Calling a moment a disaster is a judgement, and judgements can be looked at again.",
     "quote": "There is nothing either good or bad, but thinking makes it so. (Shakespeare, Hamlet, Act 2, Scene 2)"},
    {"label": "Socratic humility", "idea": "Socratic humility: you don't actually know how this will turn out. The anxious mind treats a guess as a certainty."},
    {"label": "A year from now", "idea": "Perspective of time: in a year, most of today's urgent worries won't even be remembered. Ask what will actually matter."},
    {"label": "Self-compassion", "idea": "Self-compassion, in the spirit of the Stoics: you would never speak to a friend the way an anxious mind speaks to you. Be at least as fair to yourself."},
    # Buddhist
    {"label": "The second arrow", "idea": "The Buddha's second arrow: the first arrow is what happens; the second is the worry we add on top, and that one is optional."},
    {"label": "Impermanence", "idea": "Buddhist impermanence: every state of mind arises and passes, including this one. You have outlasted every anxious moment you've ever had."},
    {"label": "Shantideva", "idea": "Shantideva: if something can be fixed, there's no need to worry about it; if it can't, worrying won't help."},
    {"label": "The worldly winds", "idea": "The Buddhist 'worldly winds': gain and loss, praise and blame, pleasure and pain all come and go for everyone. Steadiness means not being blown about by them."},
    {"label": "Ajahn Chah's glass", "idea": "Ajahn Chah's 'already broken' glass: loving something while accepting it won't last makes us less afraid of losing it."},
    {"label": "Krishnamurti's secret", "idea": "Krishnamurti's secret: late in life he told an audience, all leaning in to hear his great teaching, that his secret was simply not minding what happens. That isn't indifference. It means no longer insisting that events go a particular way, which is where most anxiety comes from.",
    "quote": "Do you want to know what my secret is? You see, I don't mind what happens. (Jiddu Krishnamurti)"},
    # Daoist
    {"label": "The old man's horse", "idea": "The old man's lost horse (a Daoist story from the Huainanzi): good luck or bad luck? We rarely know yet what an event will turn out to mean."},
    {"label": "Laozi on water", "idea": "Laozi on water: it is soft and yielding, yet nothing is better at wearing down what is hard. Gentleness is not weakness."},
    {"label": "Wu wei", "idea": "Wu wei (Daoism): forcing a solution while anxious rarely works. Sometimes the wise move is to stop pushing and let things settle."},
    {"label": "Zhuangzi's tree", "idea": "Zhuangzi's useless tree: the gnarled tree nobody wanted to cut down lived longest. Not everything has to be useful or solved to be all right."},
]

@dataclass
class LLMConfig:
    name: str
    model_id: str
    api_key_env: str
    max_tokens: Optional[int] = None  # Groq's on_demand tier caps output at 1000 tokens/min

    @property
    def api_key(self) -> Optional[str]:
        return os.getenv(self.api_key_env)

class MessModel:
    AVAILABLE_MODELS = {
        'gpt': LLMConfig('GPT 6 Sol', 'gpt-6-sol', 'OPENAI_API_KEY'),
        'claude': LLMConfig('Claude', 'claude-sonnet-5.5', 'ANTHROPIC_API_KEY'),
        'gemini': LLMConfig('Gemini 4', 'gemini-4-argon', 'GOOGLE_API_KEY'),
        'llama': LLMConfig('GPT-OSS-120B', 'groq/openai/gpt-oss-120b', 'GROQ', max_tokens=2048),  # reasoning tokens count too
        'qwen': LLMConfig('Qwen', 'groq/qwen/qwen3.8-27b', 'GROQ', max_tokens=900),
        'grok': LLMConfig('Grok 4', 'grok-4-latest', 'XAI_API_KEY'),
        'bedrock': LLMConfig('Bedrock', 'nova-pro', 'AWS_API_KEY'),
        'deepseek': LLMConfig('Deepseek', 'deepseek-chat', 'DEEPSEEK_API_KEY'),
        'mistral': LLMConfig('Mistral', 'mistral/mistral-medium-latest', 'MISTRAL_API_KEY'),
    }

    def __init__(self, model_name: str = 'gpt'):
        if model_name not in self.AVAILABLE_MODELS:
            raise ValueError(f"Invalid model name. Available models: {', '.join(self.AVAILABLE_MODELS.keys())}")
        
        # load_dotenv()
        self.model_config = self.AVAILABLE_MODELS[model_name]

        # Initialize DynamoDB client
        try:
            self.dynamodb_client = boto3.client('dynamodb')
        except (BotoCoreError, NoCredentialsError, PartialCredentialsError) as e:
            logger.error(f"AWS client initialization failed: {e}")
            raise

    def generate_message(self) -> Optional[str]:
        try:
            model = llm.get_model(self.model_config.model_id)
            model.key = self.model_config.api_key
            # Keep the choices so they can be logged to DynamoDB alongside the message
            voice_label = random.choice(list(voices))
            self.choices = {
                'voice': voices[voice_label],
                'voice_label': voice_label,
                **random.choice(ideas),
            }
            prompt = (
                f"{MASTER_PROMPT}\n"
                f"Write it in the voice of {self.choices['voice']}.\n"
                f"Idea: {self.choices['idea']}"
            )
            if 'quote' in self.choices:
                prompt += f"\nSupplied quote: {self.choices['quote']}"
            logger.info(f"Prompt:\n{prompt}")
            options = {'max_tokens': self.model_config.max_tokens} if self.model_config.max_tokens else {}
            response = model.prompt(prompt, **options)
            message = str(response) if response else "No message generated."
            # logger.info(f"Message generated: {message}")
            return message
        except Exception as e:
            logger.error(f"Failed to generate message: {e}")
            sys.exit(1)

    def get_next_id(self) -> int:
        counter_key = {'id': {'N': '0'}}
        
        response = self.dynamodb_client.update_item(
            TableName=DYNAMODB_TABLE,
            Key=counter_key,
            # Increment the 'current_id' attribute on this item
            UpdateExpression="ADD current_id :inc",
            ExpressionAttributeValues={':inc': {'N': '1'}},
            ReturnValues="UPDATED_NEW"
        )
        return int(response['Attributes']['current_id']['N'])

    def log_to_dynamodb(self, date: str, model: str, message: str, id: int, choices: Dict[str, str]) -> None:
        self.dynamodb_client.put_item(
            TableName=DYNAMODB_TABLE,
            Item={
                'id': {'N': str(id)},
                'date': {'S': date},
                'model': {'S': model},
                'message': {'S': message},
                'voice': {'S': choices['voice']},
                'idea': {'S': choices['idea']},
            }
        )
        logger.info(f"Logged to DynamoDB: id={id}, date={date}, model={model}")

    def create_notification_payload(self, message: str) -> Dict[str, Any]:
        title = "Message from a Model"
        short_message = (message[:50] + "...") if len(message) > 50 else message
        selected_image = random.randint(1, 15)

        return {
            "to": expo_push_token,
            "sound": "default",
            "title": title,
            "body": short_message,
            "data": {
                # The app shows `id` in a toast when the message body is tapped, so use it
                # to show which model, voice and idea produced this message.
                "id": f"{self.model_config.name} · {self.choices['voice_label']} · {self.choices['label']}",
                "title": random.choice([
                    "A Message from the Machine",
                    "The Computer Speaks",
                    "Robot Wisdom",
                    "Mindfulness in the Machine",
                    "The AI Oracle Speaks",
                    "The Voice of Reason",
                    "The Digital Sage",
                    "The Computer's Counsel",
                    "Ghost in the Shell",
                ]),
                "body": message,
                "imageUrl": f"https://followcrom-online.s3.eu-west-2.amazonaws.com/notifications/images/medel_{selected_image}.jpg"
            },
            "ttl": 43200,  # 12 hours, so the message still arrives if the phone is offline when it's sent
            "priority": "high",
        }

    def send_push_notification(self) -> None:
        try:
            message = self.generate_message()
            if not message:
                logger.error("No message generated.")
                return
            
            # Log to DynamoDB with UK time. A logging failure shouldn't stop today's
            # notification, so remember it and fail the run once the push is sent.
            dynamodb_failed = False
            try:
                date = datetime.now(ZoneInfo("Europe/London")).strftime('%Y-%m-%dT%H:%M:%S')
                next_id = self.get_next_id()  # Get the next incremented id
                self.log_to_dynamodb(date, self.model_config.name, message, next_id, self.choices)
            except (BotoCoreError, ClientError) as e:
                logger.error(f"Failed to log to DynamoDB: {e}")
                dynamodb_failed = True

            # Send push notification
            payload = self.create_notification_payload(message)
            response = requests.post(EXPO_PUSH_ENDPOINT, json=payload, headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
            })

            # Parse and validate Expo response — HTTP 200 can still contain per-recipient errors
            try:
                resp_json = response.json()
            except ValueError:
                logger.error("Invalid JSON response from Expo: %s", response.text)
                sys.exit(1)

            if response.status_code != 200:
                logger.error("Expo HTTP error %d: %s", response.status_code, response.text)
                sys.exit(1)

            # Expo v2 returns a "data" dict
            problems = []
            data = resp_json.get("data") or resp_json.get("errors") or []

            if isinstance(data, dict):
                status = (data.get("status") or "").lower()
                if status != "ok":
                    problems.append(data)

            if problems:
                logger.error("Expo reported errors: %s", problems)
                sys.exit(1)

            logger.info("Notification sent successfully: %s", resp_json)

            if dynamodb_failed:
                sys.exit(1)
        except Exception as e:
            logger.error(f"Error in send_push_notification: {e}")
            sys.exit(1)

if __name__ == "__main__":
    import argparse

    try:
        parser = argparse.ArgumentParser()
        parser.add_argument('--model', type=str, default='gpt') # Model you want to use
        parser.add_argument('--dry-run', action='store_true') # Print the message without logging or sending it
        args = parser.parse_args()

        model_name = args.model
        logger.info(f"Using model: {model_name}")

        try:
            model = MessModel(model_name)
            if args.dry_run:
                print(model.generate_message())
            else:
                model.send_push_notification()
        except Exception as e:
            logger.error(f"Failed to send push notification using model '{model_name}': {e}")
            sys.exit(1)
    except Exception as e:
        logger.error(f"Application initialization failed: {e}")
        sys.exit(1)
