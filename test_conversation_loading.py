#!/usr/bin/env python3
"""
Test script to verify conversation loading works correctly
"""

import json
import sys
import os

# Add the project root to the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pyside_chat.core.models.conversation_metadata import ConversationMetadata

def test_conversation_loading():
    """Test loading a conversation file"""
    
    # Test file path
    test_file = "User_history/Chat_history/conversation_20250711_181053.json"
    
    if not os.path.exists(test_file):
        print(f"Test file not found: {test_file}")
        return False
    
    try:
        # Load the conversation file
        with open(test_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        print(f"Successfully loaded conversation file: {test_file}")
        print(f"Data type: {type(data)}")
        
        # Test the format handling logic
        if isinstance(data, list):
            print("Old format detected (list)")
            conversation = data
            metadata = None
        else:
            print("New format detected (dict with metadata)")
            conversation = data.get("conversation", [])
            metadata_dict = data.get("metadata", {})
            metadata = ConversationMetadata.from_dict(metadata_dict) if metadata_dict else None
        
        print(f"Conversation length: {len(conversation)}")
        print(f"Metadata: {metadata}")
        
        # Test message format conversion
        for i, message in enumerate(conversation[:3]):  # Test first 3 messages
            print(f"\nMessage {i+1}:")
            print(f"  Raw message: {message}")
            
            if 'sender' in message:
                # Old format
                sender = message.get('sender', 'Unknown')
                content = message.get('content', '')
                is_code = message.get('is_code', False)
                tag = message.get('tag', 'user' if sender == 'You' else 'ai')
            else:
                # New format - convert role to sender and tag
                role = message.get('role', 'user')
                content = message.get('content', '')
                is_code = message.get('is_code', False)
                
                if role == 'user':
                    sender = 'You'
                    tag = 'user'
                elif role == 'assistant':
                    sender = 'AI'
                    tag = 'ai'
                elif role == 'system':
                    sender = 'System'
                    tag = 'system'
                else:
                    sender = role.title()
                    tag = 'user'
            
            print(f"  Converted: sender='{sender}', content='{content[:50]}...', tag='{tag}'")
        
        print("\n✅ Conversation loading test passed!")
        return True
        
    except Exception as e:
        print(f"❌ Conversation loading test failed: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = test_conversation_loading()
    sys.exit(0 if success else 1) 