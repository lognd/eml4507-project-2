# type: ignore
# This file is untyped because I don't want to break ABAQUS if it uses an old/stripped down version of python.

# This is to be copied into every file; it's kind of stupid, but I don't
# feel like messing with ABAQUS' Python runtime, so it will have to do.

import json

def load_arguments():
    return json.load(open("args.json"))

def save_output(**kwargs):
    json.dump(kwargs, open("res.json", "w"))
