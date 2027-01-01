import os
from google import genai
from google.genai import types
from dotenv import load_dotenv
from mcp.client.stdio import stdio_client

load_dotenv()

api_key = os.environ.get("API_KEY")
MODEL_NAME = "gemini-3.5-flash-lite"
client = genai.Client(api_key=api_key)

def call_gemini(system_prompt : str, messages : list, gemini_tools = list):
    contents = []

    for m in messages:
        
        if isinstance(m, types.Content):
            contents.append(m)

        else:
            role = "model" if m["role"]=="assistant" else "user"

            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=m["content"])]
                )
            )

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=gemini_tools
        )
    )

    return response

