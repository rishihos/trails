"""Fixed-path, public HTTPS ownership checks. No cookies, proxies or redirects."""
import socket, ssl, ipaddress, http.client, re
from html.parser import HTMLParser

class Head(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active=False
        self.done=False
        self.tokens=[]
    def handle_starttag(self,tag,attrs):
        if tag=='head' and not self.done: self.active=True
        if tag=='body': self.done=True
        if tag=='meta' and self.active and not self.done:
            a=dict(attrs)
            if a.get('name')=='crawlpay-verification': self.tokens.append(a.get('content'))
    def handle_endtag(self,tag):
        if tag=='head': self.done=True

def fetch(host,path):
    if not re.fullmatch(r'[a-z0-9.-]+',host) or '.' not in host:
        raise ValueError('Invalid host')
    addresses=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    for _,_,_,_,addr in addresses:
        ip=ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip,'ipv4_mapped',None):
            raise ValueError('A public HTTPS address is required')
    family,kind,proto,_,addr=addresses[0]
    context=ssl.create_default_context()
    with socket.socket(family,kind,proto) as raw:
        raw.settimeout(6)
        raw.connect(addr)
        with context.wrap_socket(raw,server_hostname=host) as conn:
            conn.sendall(('GET '+path+' HTTP/1.1\r\nHost: '+host+'\r\nAccept-Encoding: identity\r\nUser-Agent: CrawlPay-Verify/0.5\r\nConnection: close\r\n\r\n').encode('ascii'))
            with http.client.HTTPResponse(conn) as response:
                response.begin()
                if 300<=response.status<400: raise ValueError('Redirect detected. Register the final HTTPS hostname.')
                if response.status!=200: raise ValueError('Website returned HTTP '+str(response.status))
                return response.read(512*1024).decode('utf-8','replace')

def check(host,method,token):
    path={'wordpress':'/?crawlpay_verify=1','meta':'/','file':'/crawlpay-'+token+'.txt'}[method]
    try:
        body=fetch(host,path)
    except (OSError,http.client.HTTPException,IndexError) as e:
        raise ValueError('Could not read this HTTPS hostname. Check its certificate, DNS and hosting restrictions.') from e
    if method=='meta':
        page=Head()
        page.feed(body)
        return token in page.tokens
    return body.strip()=='crawlpay='+token
