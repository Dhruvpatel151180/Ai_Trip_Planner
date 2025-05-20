import streamlit as st
from Tripgenie import tripgenie

# Set page config without favicon or logo
st.set_page_config(page_title="TripGenie AI", layout="wide", menu_items=None)

# Directly load the trip planner page (no login)
def main():
    tripgenie()

if __name__ == "__main__":
    main()
