import praw
import google.generativeai as genai
import re
import sys
import json
import os
from time import sleep
from dotenv import load_dotenv


# Load environment variables from .env if present
load_dotenv()

# Reddit API setup using environment variables
REDDIT_CLIENT_ID = os.getenv("REDDIT_CLIENT_ID")
REDDIT_CLIENT_SECRET = os.getenv("REDDIT_CLIENT_SECRET")
REDDIT_USER_AGENT = os.getenv("REDDIT_USER_AGENT")  

reddit = None
if not REDDIT_CLIENT_ID or not REDDIT_CLIENT_SECRET or not REDDIT_USER_AGENT:
    print("Missing Reddit credentials. Set REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USER_AGENT in your environment or .env file.")
else:
    try:
        reddit = praw.Reddit(
            client_id=REDDIT_CLIENT_ID,
            client_secret=REDDIT_CLIENT_SECRET,
            user_agent=REDDIT_USER_AGENT
        )
        reddit.read_only = True
    except Exception as e:
        print(f"Failed to initialize Reddit client: {e}")
        reddit = None

# Gemini API setup using environment variables
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
model = None
if not GEMINI_API_KEY:
    print("Missing Gemini API key. Set GEMINI_API_KEY (or GOOGLE_API_KEY) in your environment or .env file.")
else:
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel('gemini-2.5-flash')
    except Exception as e:
        print(f"Failed to initialize Gemini model: {e}")
        model = None

def clean_comment(text):
    """Clean comment text by removing URLs, excessive whitespace, and short/spammy comments."""
    if not text or len(text.split()) < 5:  # Skip short comments
        return None
    # Remove URLs
    text = re.sub(r'http\S+|www\S+', '', text)
    # Remove extra whitespace
    text = ' '.join(text.split())
    return text

def build_comment_dict(comment):
    """Recursively build a dictionary for a comment and its replies (entire thread)."""
    cleaned_text = clean_comment(comment.body)
    if cleaned_text is None:
        return None
    
    comment_dict = {"text": cleaned_text}
    # Build nested replies if present
    if getattr(comment, "replies", None):
        # Ensure replies are a list-like and populated
        replies_container = comment.replies
        if replies_container:
            reply_num = 1
            nested_replies = {}
            for reply in replies_container:
                reply_dict = build_comment_dict(reply)
                if reply_dict is not None:
                    nested_replies[f"reply{reply_num}"] = reply_dict
                    reply_num += 1
            if nested_replies:
                comment_dict["replies"] = nested_replies
    return comment_dict


def _count_total_comments(comment_obj):
    """Count this comment plus all nested replies."""
    if not isinstance(comment_obj, dict):
        return 0
    total = 1
    for child in comment_obj.get("replies", {}).values():
        total += _count_total_comments(child)
    return total


def fetch_reddit_data(topic, max_posts=5):
    """Search Reddit for posts and fetch their structured comments with full threads."""
    structured_data = {}
    try:
        # Search posts in 'all' subreddit (or customize subreddits)
        posts = reddit.subreddit('all').search(query=topic, sort='relevance', limit=max_posts)
        post_num = 1
        for post in posts:
            print(f"Fetching comments for post: {post.title}")
            post_key = f"post {post_num}: {post.title}"
            structured_data[post_key] = {}
            # Insert total_comments first to preserve JSON key order
            structured_data[post_key]["total_comments"] = 0
            # Add the Reddit post URL (permalink)
            try:
                structured_data[post_key]["post_url"] = f"https://www.reddit.com{post.permalink}"
            except Exception:
                # Fallback to post.url if permalink is unavailable
                structured_data[post_key]["post_url"] = getattr(post, "url", "")
            try:
                # Expand all comments (handle 'more comments')
                post.comments.replace_more(limit=None)  # Fetch all
                comment_num = 1
                total_comments = 0
                for top_comment in post.comments:
                    comment_dict = build_comment_dict(top_comment)
                    if comment_dict:
                        comment_key = f"comment{comment_num}"
                        structured_data[post_key][comment_key] = comment_dict
                        total_comments += _count_total_comments(comment_dict)
                        comment_num += 1
                structured_data[post_key]["total_comments"] = total_comments  # includes replies
            except Exception as e:
                print(f"Error fetching comments for post {post.id}: {e}")
                continue
            # Respect Reddit rate limits
            sleep(1)
            post_num += 1
    except Exception as e:
        print(f"Error searching posts: {e}")
        return {}
    return structured_data

def analyze_comments(structured_data, topic):
    """Analyze structured comments using Gemini 1.5 Flash and return structured summary."""
    if not structured_data:
        return {"error": "No data found for analysis."}

    # Pass structured data directly to the prompt without JSON conversion
    prompt = f"""
Analyze the following structured Reddit posts and comments on "{topic}". The data is in Python dictionary format where each entry represents a Reddit post with its comments and replies.

## Data Structure:
Each entry follows this format:
{{
      "post N: <title>": {{
        "total_comments": <int>,  // includes replies
        "post_url": "https://www.reddit.com/...",
        "comment1": {{ "text": "...", "replies": {{{{ "reply1": {{{{ ... }}}}, ... }}}} }},
        "comment2": {{{{ ... }}}}
      }},
      "post M: <title>": {{{{ ... }}}}
}}

## Analysis Requirements:
- Write in **simple, beginner-friendly language**.  
- Use a **community-summary tone** when it makes sense (e.g., "people are saying...", "users are facing...", "many would like to...").  
- Do **not** overuse this phrasing — mix it naturally with clear, direct sentences.  
- Strictly do not add any extra text outside the requested sections.  
- Avoid technical jargon. If a technical term appears, explain it briefly in plain words.  
- Keep answers concise: short sentences or bullet points.  
- Do not invent or force ideas — if no insights naturally appear, say so clearly.
- The data contains comments and replies from **5 different Reddit posts combined**.  
- Look at the comments and replies of **each post separately first**, then extract insights.   
- Treat both comments and replies as equally important signals. 

---

### 1. Sentiment Analysis
- **Overall Sentiment**: Categorize as positive, negative, neutral, or mixed.  
- Phrase in community terms when useful (e.g., "Most people sound positive", "Some users are mixed", etc.).

---

### 2. User Insights

Organize insights into three sections, with a natural mix of community phrasing and clear explanations: 

#### Pain Points  
- Extract **12–20 distinct pain points** across all posts.  
- Treat both comments and replies equally.  
- Analyze each post's comments & replies before merging.    
- Keep each pain point **specific and detailed** (what the problem is + why it matters).  
- Use phrasing like: "Users are struggling with...", "People find it hard to...".  
- If multiple themes appear (e.g., confusion, setup, trust), group them under mini-headings. 
 
#### Feature Requests  
- Numbered list of user-suggested improvements.  
- Phrase like: "People would like to see...", "Users are asking for...", "Some are hoping for...".  
- Also capture unmet needs if people hint at missing things. 

#### Community Solutions  
- List workarounds or advice shared.  
- Keep short and phrase like: "Some users suggest...", "People recommend...", "A few users shared that...".  

---

### 3. Comment Demographics (Majority View)  
- Summarize **what most people are talking about** regarding the topic.  
- Group opinions into clusters (approximate percentages).  
- Phrase like: "Around 60% of people are debating...", "About 30% prefer...", "The rest are focused on...".  
- Highlight divides, majority preferences, or trending debates.

---

### 4. Potential Business Opportunities  
- Identify opportunities only if they naturally emerge.  
- Phrase like: "There is an opportunity for businesses because people are asking for...", "Some users are signaling demand for...".  
- Keep list short and specific (max 10).  
- If no opportunities: return "No significant opportunities identified from current discussions."  

---

### 5. Actionable Takeaways  
Provide **3–5 practical insights** (do not force ideas).  
- Write like: "Businesses can act now by...", "Creators should focus on...", "People’s feedback shows that...".  
- Keep each point short, clear, and universal.  

---

# Data to Analyze:
{structured_data}

**Strictly** do not add any extra text outside the requested sections.
**Strictly** return the response in the following json format and nothing else:
{{
  "sentiment_analysis": {{
    "overall_sentiment": "",
    "summary": ""
  }},
  "user_insights": {{
    "pain_points": [],
    "feature_requests": [],
    "community_solutions": []
  }},
  "comment_demographics": {{
    "majority_clusters": []
  }},
  "business_opportunities": {{[]}},
  "actionable_takeaways": {{[]}}
}}
"""
    response = model.generate_content(prompt)
    text = response.text or ""
    if text.startswith("```json"):
        text = text[7:]
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()


def extract_themes(structured_data, topic, max_themes=10):
    """extract themes from the structured data"""
    if not structured_data:
        {"error": "No data found for analysis."}
    
    prompt = f"""
You are analyzing Reddit comments about "{topic}".

Here is the data to analyze:
{structured_data}

Group user discussions into up to {max_themes} distinct **semantic themes**.  

For each theme, return:
- "theme": a short 2–5 word descriptive label
- "representative_phrases": 2–3 exact example phrases taken directly from the comments
- "volume_estimate": a rough count of how many users mentioned it

 Rules:
- Only return valid JSON, no text outside JSON.
- Beginner-friendly wording for "theme".
- Do not fabricate phrases — use actual text snippets from comments.
- If fewer themes naturally emerge, return fewer.

Output strictly in this JSON format:

{{
  "themes": [
    {{
      "theme": "",
      "representative_phrases": ["", ""],
      "volume_estimate": 0
    }}
  ]
}}
"""
    
    response = model.generate_content(prompt)
    text = response.text or ""
    if text.startswith("```json"):
        text = text[7:]
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()

def extract_topics(structured_data, topic, max_topics=15):
    """Extract popular keyword/entity topics from structured data"""
    if not structured_data:
        return {"error": "No data found for analysis."}
    
    prompt = f"""
You are analyzing Reddit comments about "{topic}".

Here is the data to analyze:
{structured_data}

Extract the **top {max_topics} popular topics or keywords** that people are discussing.  

For each topic, return:
- "topic": a short keyword or entity (e.g., "AI", "Companion", "Introduction")
- "example_quote": 1 representative example phrase from the comments
- "posts": approximate number of posts that mention it

Rules:
- Only return valid JSON, no text outside JSON.
- Keep topics simple and beginner-friendly.
- Do not fabricate phrases — use exact snippets from comments.
- Topics should be narrower than themes (specific words/phrases).

Output strictly in this JSON format:

{{
  "topics": [
    {{
      "topic": "",
      "example_quote": "",
      "posts": 0
    }}
  ]
}}
"""
    response = model.generate_content(prompt)
    text = response.text or ""
    if text.startswith("```json"):
        text = text[7:]
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()

def main():
    # Get topic from user input
    topic = input("Enter a topic to analyze: ").strip()
    if not topic:
        print("No topic provided. Exiting.")
        return
    print(f"Analyzing topic: {topic}")

    # Step 1: Fetch Reddit structured data and store in variable
    structured_data = fetch_reddit_data(topic, max_posts=5)
    if not structured_data:
        print("No data fetched. Exiting.")
        return

    print(f"Fetched data for {len(structured_data)} posts.")

    # Save structured JSON to file (for viewing the fetched comments)
    output_dir = os.path.join(os.path.dirname(__file__), 'outputs')
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, f"{topic}_comments.json")
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(structured_data, f, ensure_ascii=False, indent=2)
    print(f"Saved JSON to: {output_path}")

    # Step 2: Analyze with Gemini - pass structured_data variable directly
    summary = analyze_comments(structured_data, topic)

    themes = extract_themes(structured_data, topic)

    topics = extract_topics(structured_data, topic)
    
    # Step 3: Display results
    if isinstance(summary, dict) and "error" in summary:
        print(f"Error: {summary['error']}")
    else:
        print("\n=== Comment Analysis Summary ===")
        print(summary)
        print("\n=== Themes ===")
        print(themes)
        print("\n=== Topics ===")
        print(topics)

if __name__ == "__main__":
    main()