import xml.etree.ElementTree as ET
from .sd_xml import parse_sd_xml
from .od_xml import parse_old_tax_xml
from classifier import guess_xml_namespace

def dispatch_xml_parser(xml_path: str):
    tree = ET.parse(xml_path)
    root = tree.getroot()
    ns_str = str(root.tag)
    xml_kind = guess_xml_namespace(ns_str)
    if xml_kind == "sd":
        return parse_sd_xml(xml_path)
    else:
        return parse_old_tax_xml(xml_path)
