import pytest


def test_simple():
    """Simple test to verify pytest is working"""
    assert 1 + 1 == 2


def test_environment():
    """Test environment is properly set"""
    import os
    # This should not require any external dependencies
    assert os.path.exists(".")


class TestBasic:
    """Basic test class"""
    
    def test_addition(self):
        """Test basic addition"""
        assert 2 + 2 == 4
    
    def test_string(self):
        """Test string operations"""
        assert "hello".upper() == "HELLO"