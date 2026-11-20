import io,os,tempfile,time,unittest
from PIL import Image,ImageChops
os.environ['DATA_DIR']=tempfile.mkdtemp(prefix='watermark-test-')
from watermark_service.main import app as application
class UploadTests(unittest.TestCase):
 def setUp(self): self.client=application.test_client()
 def photo(self,fmt='PNG'):
  b=io.BytesIO();Image.open('pod_system_tester/fixtures/sample.'+('png' if fmt=='PNG' else 'jpg')).convert('RGB').save(b,format=fmt);b.seek(0);return b
 def test_full_flow(self):
  for ext,fmt in [('png','PNG'),('jpg','JPEG')]:
   r=self.client.post('/watermark-jobs',data={'file':(self.photo(fmt),'photo.'+ext),'ai_status':'both','ai_tools':['stable_diffusion','firefly']});self.assertEqual(r.status_code,202);job=r.json
   for _ in range(100):
    job=self.client.get('/watermark-jobs/'+job['id']).json
    if job['status'] in ('completed','failed'):break
    time.sleep(.02)
   self.assertEqual(job['status'],'completed');r=self.client.get(job['resultUrl']);self.assertEqual(r.status_code,200)
   image=Image.open(io.BytesIO(r.data));self.assertEqual(image.format,fmt);original=Image.open(self.photo(fmt)).convert('RGB');self.assertEqual(image.size,original.size)
   self.assertIsNotNone(ImageChops.difference(image.convert('RGB'),original).getbbox())
 def test_rejections(self):
  self.assertEqual(self.client.post('/watermark-jobs').status_code,400)
  self.assertEqual(self.client.post('/watermark-jobs',data={'file':(io.BytesIO(b'bad'),'file.mp4')}).status_code,400)
  self.assertEqual(self.client.post('/watermark-jobs',data={'file':(io.BytesIO(b'bad'),'file.gif')}).status_code,415)
  self.assertEqual(self.client.post('/watermark-jobs',data={'file':(io.BytesIO(b'bad'),'file.png')}).status_code,400)
  self.assertEqual(self.client.get('/watermark-jobs/missing').status_code,404)
  self.assertEqual(self.client.post('/detect').status_code,400)
  self.assertEqual(self.client.post('/watermark-jobs',data={'file':(self.photo(),'file.png'),'payload':'x'*65}).status_code,400)
  self.assertEqual(self.client.post('/watermark-jobs',data={'file':(io.BytesIO(b'x'*100_000_001),'file.png')}).status_code,413)
 def test_file_size_boundaries_for_embed_and_detect(self):
  from unittest.mock import patch
  from watermark_service import main
  fields={'ai_status':'both','ai_tools':['stable_diffusion','firefly']}
  # Stub the measured byte count to exercise exact boundaries without allocating
  # two more 100 MB files. The real oversized multipart upload is tested above.
  for endpoint in ['/watermark-jobs','/detect']:
   with self.subTest(endpoint=endpoint), patch.object(main,'get_file_size',return_value=100_000_001):
    response=self.client.post(endpoint,data={'file':(self.photo(),'file.png'),**fields})
    self.assertEqual(response.status_code,413)
   with self.subTest(endpoint=endpoint), patch.object(main,'get_file_size',return_value=100_000_000), patch.object(main,'create_image_job',return_value={'id':'boundary','status':'queued'}), patch.object(main.WatermarkService,'detect',return_value={'detected':False,'confidence':0.0,'mediaKind':'image'}):
    response=self.client.post(endpoint,data={'file':(self.photo(),'file.png'),**fields})
    self.assertEqual(response.status_code,202 if endpoint=='/watermark-jobs' else 200)
 def test_frontend_and_health(self):
  self.assertEqual(self.client.get('/health').json['status'],'ok');self.assertEqual(self.client.get('/').status_code,200)
  self.assertIn(b'window.location.origin',self.client.get('/config.js').data);self.assertEqual(self.client.get('/application.py').status_code,404)
if __name__=='__main__':unittest.main()
