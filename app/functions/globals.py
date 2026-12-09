'''
Copyright 2023

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
'''

from app import app, db, celery, mail
from app.models import *
import GLOBALS
import json
from flask import render_template
import time
import threading
from sqlalchemy.sql import func, or_, alias, distinct, and_, literal_column, case
from sqlalchemy import desc, insert, delete, select, update, select
from sqlalchemy.orm import joinedload
import random
import string
from datetime import datetime, timedelta
import re
import math
import boto3
from config import Config
import redis
import os
import jwt
import traceback
from flask_mail import Message
import signal
import sys
import importlib
from pkg_resources import resource_filename
from botocore.exceptions import ClientError
import requests
import tempfile
from PIL import Image as pilImage
from PIL import ImageOps
import pyexifinfo
import hashlib
from multiprocessing.pool import ThreadPool as Pool
from iptcinfo3 import IPTCInfo
import piexif
import io
import pandas as pd
import pytz
import timezonefinder
import secrets
from celery.result import allow_join_result, AsyncResult
from gpuworker.worker import segment_and_pose
from miewID_worker.worker import miewid_prepare
import numpy 
from sqlalchemy.sql.expression import cast
import sqlalchemy as sa
from app.functions.delete import delete_clusters
from depthworker.worker import depth_estimate
import array

# def cleanupWorkers(one, two):
#     '''
#     Reschedules all active Celery tasks on app shutdown. Docker stop flask, and then docker-compose down when message appears. Alternatively, if you do 
#     not wish to reschedule the currently active Celery tasks, use docker kill flask instead.
#     '''

#     # Stop all task consumption
#     allQueues = ['default'] #default needs to be first
#     allQueues.extend([queue for queue in Config.QUEUES if queue not in allQueues])
#     allQueues.extend([r[0] for r in db.session.query(Classifier.name).all()])
#     for queue in allQueues:
#         celery.control.cancel_consumer(queue)

#     app.logger.info('')
#     app.logger.info('*********************************************************')
#     app.logger.info('')
#     app.logger.info('All queues cancelled. Revoking active tasks...')
    
#     # revoke active and reserved tasks
#     active_tasks = []
#     inspector = celery.control.inspect()
#     inspector_reserved = inspector.reserved()
#     inspector_active = inspector.active()
#     defaultWorkerNames = ['default_worker','traptagger_worker','ram_worker']

#     if inspector_active!=None:
#         for worker in inspector_active:
#             if any(name in worker for name in defaultWorkerNames): active_tasks.extend(inspector_active[worker])
#             for task in inspector_active[worker]:
#                 try:
#                     celery.control.revoke(task['id'], terminate=True)
#                 except:
#                     pass
    
#     if inspector_reserved != None:
#         for worker in inspector_reserved:
#             if any(name in worker for name in defaultWorkerNames): active_tasks.extend(inspector_reserved[worker])
#             for task in inspector_reserved[worker]:
#                 try:
#                     celery.control.revoke(task['id'], terminate=True)
#                 except:
#                     pass

#     app.logger.info('Active tasks revoked. Flushing queues...')

#     # Flush all other (non-default) queues
#     for queue in allQueues:
#         if queue not in ['default','ram_intensive','short']:
#             while True:
#                 task = GLOBALS.redisClient.blpop(queue, timeout=1)
#                 if not task:
#                     break

#     app.logger.info('Queues flushed. Rescheduling active tasks...')

#     # Reschedule default queue tasks
#     for active_task in active_tasks:
#         for function_location in ['app.routes','app.functions.admin','app.functions.annotation','app.functions.globals',
#                                     'app.functions.imports','app.functions.individualID','app.functions.results']:
#             if function_location in active_task['name']:
#                 module = importlib.import_module(function_location)
#                 function_name = re.split(function_location+'.',active_task['name'])[1]
#                 active_function = getattr(module, function_name)
#                 break
#         kwargs = active_task['kwargs']
#         # priority = active_task['delivery_info']['priority']
#         if 'ram_worker' in active_task['hostname']:
#             queue = 'ram_intensive'
#         elif 'short_worker' in active_task['hostname']:
#             queue = 'short'
#         else:
#             queue = 'default'
#         app.logger.info('Rescheduling {} with args {}'.format(active_task['name'],kwargs))
#         active_function.apply_async(kwargs=kwargs, queue=queue) #, priority=priority)

#     #Ensure redis db is saved
#     app.logger.info('Saving redis db...')
#     GLOBALS.redisClient.save()
#     app.logger.info('Redis db saved')

#     app.logger.info('')
#     app.logger.info('*********************************************************')
#     app.logger.info('')
#     app.logger.info('                 Exited Gracefully!')
#     app.logger.info('          You may docker-compose down now')
#     app.logger.info('')
#     app.logger.info('*********************************************************')
#     app.logger.info('')

#     sys.exit(0)

# signal.signal(signal.SIGTERM, cleanupWorkers) #only necessary one
# signal.signal(signal.SIGINT, cleanupWorkers)
# signal.signal(signal.SIGABRT, cleanupWorkers)

@celery.task(bind=True,max_retries=5,ignore_result=True)
def checkQueueingProcessing(self,task_id):
    '''
    Celery task helper function for completion of knockdown analysis. Periodically checks queueing and processing statuses of survey trapgroups and 
    returns survey status to success state on completion.

        Parameters:
            task_id (int): Task on which knockdown analysis was performed
    '''
    
    try:
        task = db.session.query(Task).get(task_id)
        queueing = db.session.query(Trapgroup).filter(Trapgroup.survey_id==task.survey_id).filter(Trapgroup.queueing==True).count()
        processing = db.session.query(Trapgroup).filter(Trapgroup.survey_id==task.survey_id).filter(Trapgroup.processing==True).count()

        if queueing==0 and processing==0:
            task.status = 'SUCCESS'
            db.session.commit()
        else:
            checkQueueingProcessing.apply_async(kwargs={'task_id': task_id}, countdown=30, queue='priority', priority=9)

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

def get_region_name(region_code):
    '''Translates AWS redion codes to names.'''
    default_region = 'EU (Ireland)'
    endpoint_file = resource_filename('botocore', 'data/endpoints.json')
    try:
        with open(endpoint_file, 'r') as f:
            data = json.load(f)
        return data['partitions'][0]['regions'][region_code]['description']
    except IOError:
        return default_region

def get_price(region, instance, os):
    try:
        '''Returns the on-demand price of the desired instance.'''
        pricing_region = get_region_name(region)
        pricing_client = boto3.client('pricing', region_name=region)

        FLT = '[{{"Field": "tenancy", "Value": "shared", "Type": "TERM_MATCH"}},'\
        '{{"Field": "operatingSystem", "Value": "{o}", "Type": "TERM_MATCH"}},'\
        '{{"Field": "preInstalledSw", "Value": "NA", "Type": "TERM_MATCH"}},'\
        '{{"Field": "instanceType", "Value": "{t}", "Type": "TERM_MATCH"}},'\
        '{{"Field": "location", "Value": "{r}", "Type": "TERM_MATCH"}},'\
        '{{"Field": "capacitystatus", "Value": "Used", "Type": "TERM_MATCH"}}]'
        
        f = FLT.format(r=pricing_region, t=instance, o=os)
        data = pricing_client.get_products(ServiceCode='AmazonEC2', Filters=json.loads(f))
        od = json.loads(data['PriceList'][0])['terms']['OnDemand']
        id1 = list(od)[0]
        id2 = list(od[id1]['priceDimensions'])[0]
        return od[id1]['priceDimensions'][id2]['pricePerUnit']['USD']
    except:
        return None

def getQueueLengths():
    '''Returns a dictionary of all Redis queues and their length.'''
    queues = {}
    for queue in Config.QUEUES:
        queueLength = GLOBALS.redisClient.llen(queue)
        if Config.DEBUGGING: print('{} queue length: {}'.format(queue,queueLength))
        if queueLength: queues[queue] = queueLength

    for queue in [r[0] for r in db.session.query(Classifier.queue).filter(Classifier.queue!=None).distinct().all()]:
        queueLength = GLOBALS.redisClient.llen(queue)
        if Config.DEBUGGING: print('{} queue length: {}'.format(queue,queueLength))
        if queueLength: queues[queue] = queueLength

    return queues

def getImagesProcessing():
    '''Gets the quantities of images being processed'''
    commit = False
    images_processing = {'total': 0, 'celery': 0}
    surveys = db.session.query(Survey).filter(Survey.images_processing!=0).distinct().all()
    for survey in surveys:
        images_processing['total'] += survey.images_processing
        if not survey.processing_initialised:
            if survey.status == 'Importing':
                images_processing['celery'] += survey.images_processing
            elif survey.status == 'Classifying':
                if survey.classifier.name not in images_processing.keys(): images_processing[survey.classifier.name] = 0
                images_processing[survey.classifier.name] += survey.images_processing
            survey.processing_initialised = True
            commit = True
            # db.session.commit()
    return images_processing, commit

def getInstanceCount(client,queue,ami,host_ip,instance_types):
    '''Returns the count of running instances for the given queue'''
    instance_count = 0
    filters = [
        {
            'Name': 'instance-type',
            'Values': instance_types
        },
        {
            'Name': 'image-id',
            'Values': [ami]
        },          
        {
            'Name': 'tag:queue',
            'Values': [queue]
        },
        {
            'Name': 'tag:host',
            'Values': [str(host_ip)]
        },
        {
            'Name': 'instance-state-name',
            'Values': ['running','pending']
        }
    ]
    
    resp = client.describe_instances(
        Filters=filters,
        MaxResults=100
    )

    while True:
        for reservation in resp["Reservations"]:
            for instance in reservation["Instances"]:
                instance_count += 1
        if 'NextToken' in resp.keys() and resp['NextToken']:
            resp = client.describe_instances(
                Filters=filters,
                MaxResults=100,
                NextToken=resp['NextToken']
            )
        else:
            print('EC2 instances active for {}: {}'.format(queue,instance_count))
            return instance_count

def getInstancesRequired(current_instances,queue_type,queue_length,total_images_processing,last_launch,rate,launch_delay,max_instances):
    '''Returns the number of instances required for a particular queue'''

    instances_required = 0

    # Parallel queue workers are limited to aim for an ~hour-long inference process
    if queue_type == 'time':
        instances_required = total_images_processing/rate

        if current_instances == 0:
            instances_required = math.ceil(instances_required)
        else:
            instances_required = round(instances_required)-current_instances

    # Workers are scaled according to the work available
    elif queue_type == 'rate':
        if (current_instances == 0) or ((round((datetime.utcnow()-datetime(1970, 1, 1)).total_seconds()) - last_launch) > launch_delay):
            instances_required = queue_length/rate

            if current_instances == 0:
                instances_required = math.ceil(instances_required)
            else:
                instances_required = math.floor(instances_required)

    # Jobs that have a local queue should only scale up if the server is overwhelmed
    elif queue_type == 'local':
        if ((round((datetime.utcnow()-datetime(1970, 1, 1)).total_seconds()) - last_launch) > launch_delay):
            instances_required = math.ceil(queue_length/rate)-1

    if instances_required > max_instances: instances_required = max_instances
    if instances_required < 0: instances_required = 0

    return instances_required

def launch_instances(queue,ami,user_data,instances_required,idle_multiplier,ec2,instances,instance_rates,git_pull,subnet):
    '''Launches the required EC2 instances'''

    kwargs = {
        'ImageId':ami,
        'KeyName':Config.KEY_NAME,
        'MaxCount':1,
        'MinCount':1,
        'Monitoring':{'Enabled': True},
        'SecurityGroupIds':[Config.SG_ID],
        'SubnetId':subnet,
        'DisableApiTermination':False,
        'DryRun':False,
        'EbsOptimized':False,
        'InstanceInitiatedShutdownBehavior':'terminate',
        'TagSpecifications':[
            {
                'ResourceType': 'instance',
                'Tags': [
                    {
                        'Key': 'queue',
                        'Value': queue
                    },
                    {
                        'Key': 'host',
                        'Value': str(Config.HOST_IP)
                    }
                ]
            },
        ]
    }

    # Command to be sent to the image
    userData = ''
    if git_pull:
        userData += 'cd /home/ubuntu/TrapTagger;'
        userData += ' chown -R root /home/ubuntu/TrapTagger;'
        userData += ' git fetch --all;'
        userData += ' git checkout {};'.format(Config.BRANCH)
        userData += ' git pull; '
        userData += 'cd /home/ubuntu/TrapTagger/WorkR;'
        userData += ' chown -R root /home/ubuntu/TrapTagger/WorkR;'
        userData += ' git fetch --all;'
        if queue=='statistics':
            userData += ' git checkout master;'
        else:
            userData += ' git checkout server;'
        userData += ' git pull; '
    userData += 'cd /home/ubuntu; '
    userData += user_data

    #Determine the cheapest option by calculating th cost per image of all instance types
    # Add spot instance pricing
    costPerImage = {}
    # for instance in instances:
    #     prices = client.describe_spot_price_history(
    #         InstanceTypes=[instance],
    #         MaxResults=1,
    #         ProductDescriptions=['Linux/UNIX']
    #     )

    #     if len(prices['SpotPriceHistory']) > 0:
    #         costPerImage[instance+',spot'] = float(prices['SpotPriceHistory'][0]['SpotPrice'])/instance_rates[instance]

    # Add on-demand prices to list
    for instance in instances:
        price = get_price('us-east-1', instance, 'Linux')
        if price: costPerImage[instance+',demand'] = float(price)/instance_rates[instance]

    # cheapestInstance = min(costPerImage, key=costPerImage.get)
    orderedInstances = {k: v for k, v in sorted(costPerImage.items(), key=lambda item: item[1])}
        
    #Launch instances - try launch cheapest, if no capacity, launch the next cheapest
    for n in range(round(instances_required)):
        #jitter idle check so that a whole bunch of instances down shutdown together
        kwargs['UserData'] = '#!/bin/bash\n { ' + userData.format(randomString(),queue).replace('IDLE_MULTIPLIER',str(round(idle_multiplier*random.uniform(0.5, 1.5)))) + ';} > /home/ubuntu/launch.log 2>&1'
        for item in orderedInstances:
            pieces = re.split(',',item)
            kwargs['InstanceType'] = pieces[0]
            if pieces[1] == 'spot':
                kwargs['InstanceMarketOptions'] = {
                    'MarketType': 'spot',
                    'SpotOptions': {
                        'SpotInstanceType': 'one-time',
                        'InstanceInterruptionBehavior': 'terminate'
                    }
                }
            
            else:
                try:
                    del kwargs['InstanceMarketOptions']
                except:
                    pass

            try:
                ec2.create_instances(**kwargs)
                app.logger.info('Launched {} {} instance for {} queue.'.format(pieces[1],kwargs['InstanceType'],queue))
                GLOBALS.redisClient.set(queue+'_last_launch',round((datetime.utcnow()-datetime(1970, 1, 1)).total_seconds()))
                break

            except ClientError:
                # Handle insufficient capacity
                pass

    return True

def updateTaskCompletionStatus(task_id):
    '''
    Updates the various task-level counts and completion statuses.

        Parameters:
            task_id (int): Task that must be checked.
    '''

    complete = True
    task = db.session.query(Task).get(task_id)

    subq = db.session.query(labelstable.c.cluster_id.label('clusterID'), func.count(distinct(labelstable.c.label_id)).label('labelCount')) \
                            .join(Cluster,Cluster.id==labelstable.c.cluster_id) \
                            .filter(Cluster.task_id==task_id) \
                            .group_by(labelstable.c.cluster_id) \
                            .subquery()

    task.unchecked_multi_count = db.session.query(func.count(distinct(Cluster.id))) \
                    .join(Image,Cluster.images) \
                    .join(Detection) \
                    .join(Labelgroup) \
                    .join(subq, subq.c.clusterID==Cluster.id) \
                    .filter(Labelgroup.task_id==task_id) \
                    .filter(Labelgroup.checked==False) \
                    .filter(Cluster.task_id==task_id) \
                    .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                    .filter(Detection.static==False) \
                    .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                    .filter(subq.c.labelCount>1).scalar()
                    
    task.unlabelled_animal_cluster_count = db.session.query(func.count(distinct(Cluster.id))) \
                    .join(Image, Cluster.images)\
                    .join(Detection)\
                    .join(Labelgroup)\
                    .filter(Labelgroup.task_id==task_id)\
                    .filter(Cluster.task_id==int(task_id))\
                    .filter(~Labelgroup.labels.any())\
                    .filter(Detection.static==False)\
                    .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                    .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
                    .scalar()
    
    if task.unlabelled_animal_cluster_count > 0:
        complete = False
    task.init_complete = complete

    task.infoless_count = db.session.query(func.count(distinct(Cluster.id))) \
                    .join(Image, Cluster.images)\
                    .join(Detection)\
                    .join(Labelgroup)\
                    .filter(Labelgroup.task_id==task_id)\
                    .filter(Cluster.task_id==int(task_id))\
                    .filter(Labelgroup.labels.any())\
                    .filter(~Labelgroup.tags.any())\
                    .filter(Detection.static==False)\
                    .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                    .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
                    .scalar()
                    
    # VHL counts
    vhl_counts = db.session.query(
                    func.count(distinct(Cluster.id)),
                    func.count(distinct(case((detectionTags.c.labelgroup_id==None, Cluster.id)))),
                    func.count(distinct(case((Labelgroup.checked==False, Labelgroup.id)))),
                    func.count(distinct(Image.id)),
                    func.count(distinct(Labelgroup.id)),
                    func.count(distinct(case((Detection.distance!=None, Labelgroup.id))))
                )\
                .select_from(Labelgroup)\
                .join(detectionLabels, detectionLabels.c.labelgroup_id==Labelgroup.id)\
                .join(Detection, Labelgroup.detection_id==Detection.id)\
                .join(Image, Detection.image_id==Image.id)\
                .join(Cluster, Image.clusters)\
                .outerjoin(detectionTags, detectionTags.c.labelgroup_id==Labelgroup.id)\
                .filter(detectionLabels.c.label_id==GLOBALS.vhl_id)\
                .filter(Labelgroup.task_id==task_id)\
                .filter(Cluster.task_id==task_id)\
                .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                .filter(Detection.static==False)\
                .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
                .one()

    task.vhl_count = vhl_counts[0]
    task.infoless_vhl_count = vhl_counts[1]
    task.vhl_bounding_count = vhl_counts[2]
    task.vhl_image_count = vhl_counts[3]
    task.vhl_sighting_count = vhl_counts[4]
    task.vhl_distance_count = vhl_counts[5]
    
    cluster_sq = db.session.query(Cluster.id)\
                            .join(Image, Cluster.images)\
                            .join(Detection)\
                            .filter(Cluster.task_id==task_id)\
                            .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                            .distinct().subquery()             

    task.empty_count = db.session.query(func.count(distinct(Image.id))) \
                        .join(Cluster, Image.clusters)\
                        .join(Detection)\
                        .join(Labelgroup)\
                        .outerjoin(cluster_sq, cluster_sq.c.id==Cluster.id)\
                        .filter(cluster_sq.c.id==None)\
                        .filter(Cluster.task_id==task_id)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Labelgroup.checked==False)\
                        .scalar()

    db.session.commit()

    return True

# def clusterIdComplete(task_id,label_id):
#     '''
#     Returns whether the first stage of individual identification has been completed for a particular task and label combination.

#         Parameters:
#             task_id (int): The task to be checked
#             label_id (int): The label to be checked
#     '''

#     label = db.session.query(Label).get(label_id)
#     task = db.session.query(Task).get(task_id)

#     check = db.session.query(Detection)\
#                         .join(Labelgroup)\
#                         .filter(Labelgroup.task_id==task_id)\
#                         .filter(Labelgroup.labels.contains(label))\
#                         .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
#                         .filter(Detection.static == False) \
#                         .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
#                         .distinct().first()

#     if check:
#         identified = db.session.query(Detection)\
#                             .join(Labelgroup)\
#                             .join(Individual, Detection.individuals)\
#                             .filter(Labelgroup.labels.contains(label))\
#                             .filter(Individual.species==label.description)\
#                             .filter(Labelgroup.task_id==task_id)\
#                             .filter(Individual.tasks.contains(task))\
#                             .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
#                             .filter(Detection.static == False) \
#                             .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
#                             .subquery()

#         count = db.session.query(Detection)\
#                             .outerjoin(identified,identified.c.id==Detection.id)\
#                             .join(Labelgroup)\
#                             .filter(Labelgroup.task_id==task_id)\
#                             .filter(Labelgroup.labels.contains(label))\
#                             .filter(identified.c.id==None)\
#                             .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
#                             .filter(Detection.static == False) \
#                             .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
#                             .distinct().count()

#         if count==0:
#             return True
    
#     return False

def updateIndividualIdStatus(task_id):
    '''Updates the icID_allowed status of all labels of a specified task, based on whether the first stage of individual identification has been completed.'''
    
    labels = db.session.query(Label).filter(Label.task_id==task_id).filter(~Label.children.any()).all()
    task = db.session.query(Task).get(task_id)
    IndividualTask = alias(Task)
    for label in labels:
        individualsSQ = db.session.query(Individual.id)\
                            .filter(Individual.species==label.description)\
                            .filter(Individual.tasks.contains(task))\
                            .subquery()

        label.unidentified_count = db.session.query(func.count(distinct(Cluster.id))) \
                            .join(Image,Cluster.images)\
                            .join(Detection)\
                            .outerjoin(individualDetections,individualDetections.c.detection_id==Detection.id)\
                            .outerjoin(individualsSQ,individualDetections.c.individual_id==individualsSQ.c.id)\
                            .join(Labelgroup)\
                            .filter(Cluster.task_id==task_id)\
                            .filter(Labelgroup.task_id==task_id)\
                            .join(detectionLabels, detectionLabels.c.labelgroup_id==Labelgroup.id)\
                            .filter(detectionLabels.c.label_id==label.id)\
                            .filter(individualsSQ.c.id==None)\
                            .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                            .filter(Detection.static == False) \
                            .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                            .scalar()

        check = db.session.query(Detection.id)\
                            .join(Labelgroup)\
                            .filter(Labelgroup.task_id==task_id)\
                            .join(detectionLabels, detectionLabels.c.labelgroup_id==Labelgroup.id)\
                            .filter(detectionLabels.c.label_id==label.id)\
                            .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                            .filter(Detection.static == False) \
                            .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                            .first()

        if check and (label.unidentified_count==0):
            label.icID_allowed = True
        else:
            label.icID_allowed = False
            label.icID_q1_complete = False
        
        label.icID_count = checkForIdWork([label.task_id],label.description,'-1')
        
        # Check if multi-task (area id) has been launched - if so independent ID id not be allowed
        tasks_count = db.session.query(func.count(distinct(Task.id))) \
                            .join(Individual,Task.individuals)\
                            .join(IndividualTask,Individual.tasks)\
                            .filter(Individual.species==label.description)\
                            .filter(IndividualTask.c.id==task_id)\
                            .scalar()
        if tasks_count > 1:
            label.indID_allowed = False 
        else: 
            label.indID_allowed = True

    # Check if task has had area_id launched
    area_tasks_count = db.session.query(func.count(distinct(Task.id))) \
                        .join(Individual,Task.individuals)\
                        .join(IndividualTask,Individual.tasks)\
                        .filter(IndividualTask.c.id==task_id)\
                        .scalar()
    if area_tasks_count > 1:
        task.areaID_library = True 
    else:
        task.areaID_library = False

    db.session.commit()

    return True

@celery.task(bind=True,max_retries=5,ignore_result=True)
def removeFalseDetections(self,cluster_id,undo):
    '''
    Celery task for marking false detections as static. Takes all relevent detections from a cluster marked as containing nothing, and marks all high-IOU detections 
    from the same camera as static.
    '''

    try:
        cluster = db.session.query(Cluster).get(cluster_id)
        task_id = cluster.task_id
        trapgroup_id = cluster.images[0].camera.trapgroup.id
        survey_id = cluster.task.survey_id

        if cluster:
            detections = db.session.query(Detection).join(Image).filter(Image.clusters.contains(cluster)).filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)).filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)).distinct().all()

            if undo:
                if Config.DEBUGGING: app.logger.info('Undoing the removal of false detections assocated with nothing-labelled cluster {}'.format(cluster_id))
                staticState = False
            else:
                if Config.DEBUGGING: app.logger.info('Removing false detections assocated with nothing-labelled cluster {}'.format(cluster_id))
                staticState = True

            images = []
            for detection in detections:
                # Find and mark as static all high IOU detections if detection is large enough
                if ((detection.right-detection.left)*(detection.bottom-detection.top)) < 0.1:
                    query = """
                        SELECT
                            id2
                        FROM
                            (SELECT 
                                det1.id as id1,
                                det2.id as id2,
                                image1.camera_id as cam_id,
                                GREATEST(LEAST(det1.right,det2.right)-GREATEST(det1.left,det2.left),0)*
                                GREATEST(LEAST(det1.bottom,det2.bottom)-GREATEST(det1.top,det2.top),0) as intersection,
                                (det1.right-det1.left)*(det1.bottom-det1.top) AS area1,
                                (det2.right-det2.left)*(det2.bottom-det2.top) AS area2
                            FROM
                                detection as det1 
                                JOIN detection as det2 
                                JOIN image as image1 
                                JOIN image as image2 
                            ON
                                image1.camera_id = image2.camera_id
                                AND image1.id = det1.image_id
                                AND image2.id = det2.image_id
                                AND det1.id != det2.id
                            WHERE
                                det1.id = {}
                                AND ({})
                            ) as sq1
                        WHERE
                            area2 < 0.1
                            AND sq1.intersection / (sq1.area1 + sq1.area2 - sq1.intersection) > 0.65
                    """

                    resultproxy = db.session.execute(query.format(str(detection.id),'OR'.join([ ' (det2.source = "{}" AND det2.score > {}) '.format(model,Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS])))

                    d, result = {}, []
                    for rowproxy in resultproxy:
                        for column, value in rowproxy.items():
                            d = {**d, **{column: value}}
                        result.append(d)

                    detection.static = staticState
                    images.append(detection.image)

                    for row in result:
                        newDetection = db.session.query(Detection).get(row['id2'])
                        newDetection.static = staticState
                        images.append(newDetection.image)

                    db.session.commit()

            # TODO: add a user interface to check user-labelled clusters that have all their detections removed?
            # For now just adding back all of the detections if the above happens
            clusters = db.session.query(Cluster)\
                                .join(Image,Cluster.images)\
                                .join(Camera)\
                                .outerjoin(Detection)\
                                .filter(Camera.trapgroup_id==trapgroup_id)\
                                .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                                .filter(Detection.static==False)\
                                .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
                                .filter(Detection.id==None)\
                                .filter(Cluster.user_id!=1)\
                                .filter(Cluster.labels.any())\
                                .distinct().all()

            for cluster in clusters:
                detections = db.session.query(Detection)\
                                    .join(Image)\
                                    .filter(Image.clusters.contains(cluster))\
                                    .filter(Detection.static==True)\
                                    .distinct().all()
                
                for detection in detections:
                    detection.static=False

            db.session.commit()

            for image in set(images):
                image.detection_rating = detection_rating(image)
            db.session.commit()
            
            re_evaluate_trapgroup_examined(trapgroup_id,task_id)

            trapgroup = db.session.query(Trapgroup).get(trapgroup_id)
            trapgroup.processing = False
            trapgroup.active = True
            GLOBALS.redisClient.lrem('trapgroups_'+str(survey_id),0,trapgroup.id)
            GLOBALS.redisClient.rpush('trapgroups_'+str(survey_id),trapgroup.id) 
            db.session.commit()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return ""

# def populateMutex(task_id,user_id=None):
#     '''Checks for and populates the mutex globals for a given task, and optional user combination.'''
#     try:
#         task = db.session.query(Task).get(task_id)
#         if task_id not in GLOBALS.mutex.keys():
#             if task and (task.status in ['PROGRESS','Processing','Knockdown Analysis']):
#                 GLOBALS.mutex[task_id] = {
#                     'global': threading.Lock(),
#                     # 'user': {},
#                     'job': threading.Lock(),
#                     'trapgroup': {}
#                 }

#                 for trapgroup in task.survey.trapgroups:
#                     GLOBALS.mutex[task_id]['trapgroup'][trapgroup.id] = threading.Lock()
            
#             else:
#                 return False
#         else:
#             if task and (task.status not in ['PROGRESS','Processing','Knockdown Analysis']):
#                 GLOBALS.mutex.pop(task_id, None)

#         # if user_id:
#         #     user = db.session.query(User).get(user_id)
#         #     if user:
#         #         if user_id not in GLOBALS.mutex[task_id]['user'].keys():
#         #             if user.passed not in ['cTrue', 'cFalse', 'true', 'false']:
#         #                 GLOBALS.mutex[task_id]['user'][user_id] = threading.Lock()
#         #             else:
#         #                 return False
#         #         else:
#         #             if user.passed in ['cTrue', 'cFalse', 'true', 'false']:
#         #                 GLOBALS.mutex[task_id]['user'].pop(user_id, None)

#     except:
#         return False
   
#     return True

@celery.task(bind=True,max_retries=5,ignore_result=True)
def finish_knockdown(self,rootImageID, task, current_user_id, reclusteringTimestamp=None, lastImageID=None):
    '''
    Celery task for marking a camera as knocked down. Combines all images into a new cluster, and reclusters the images from the other cameras.

        Parameters:
            rootImageID (int): The image viewed by the user when they marked a cluster as knocked down
            task (int/db object): The task being tagged
            current_user_id (int): The user who annotated the knock down
            reclusteringTimestamp (datetime): The starting timestamp for the reclustering process
            lastImageID (int): The last image from the sequence that is known to be knocked down
    '''
    
    try:
        if Config.DEBUGGING: app.logger.info('Started finish_knockdown for image ' + str(rootImageID))

        task = db.session.query(Task).get(task)
        task_id = task.id

        rootImage = db.session.query(Image).get(rootImageID)
        trapgroup = db.session.query(Trapgroup).join(Camera).join(Image).filter(Image.id==rootImageID).first()
        trapgroup_id = trapgroup.id
        downLabel = db.session.query(Label).get(GLOBALS.knocked_id)

        if Config.DEBUGGING: app.logger.info('Continuing finish_knockdown for image ' + str(rootImageID))

        # Check out trapgroup
        trapgroup.processing = True
        trapgroup.active = False
        trapgroup.user_id = None
        db.session.commit()

        cluster = Cluster(user_id=current_user_id, labels=[downLabel], timestamp=datetime.utcnow(), task=task)
        db.session.add(cluster)

        #Move images to new cluster
        images = db.session.query(Image) \
                        .join(Camera) \
                        .filter(Camera.cameragroup_id==rootImage.camera.cameragroup_id) \
                        .filter(Image.corrected_timestamp >= rootImage.corrected_timestamp)

        if lastImageID:
            lastImage = db.session.query(Image).get(lastImageID)
            images = images.filter(Image.corrected_timestamp <= lastImage.corrected_timestamp)

        # imageSQ = images.subquery()
        images = images.distinct().all() 
        cluster.images = images

        if Config.DEBUGGING: app.logger.info('{} images knocked down'.format(len(images)))

        from app.functions.imports import classifyCluster
        cluster.classification = classifyCluster(cluster)

        labelgroups = db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Camera)\
                                .filter(Camera.cameragroup_id==rootImage.camera.cameragroup_id) \
                                .filter(Image.corrected_timestamp >= rootImage.corrected_timestamp) \
                                .filter(Labelgroup.task_id==task_id)
                                
        if lastImageID: labelgroups = labelgroups.filter(Image.corrected_timestamp <= lastImage.corrected_timestamp)

        labelgroups = [r[0] for r in labelgroups.distinct().all()]

        if Config.DEBUGGING: app.logger.info('{} labelgroups knocked down'.format(len(labelgroups)))

        for chunk in chunker(labelgroups,1000):
            db.session.query(detectionLabels).filter(detectionLabels.c.labelgroup_id.in_(chunk)).delete(synchronize_session=False)
            insert_values = [{'labelgroup_id': labelgroup_id, 'label_id': downLabel.id} for labelgroup_id in chunk]
            db.session.execute(insert(detectionLabels), insert_values)

        db.session.commit()

        # recluster
        prepTask(task_id=task.id,trapgroup_ids=[trapgroup_id],timestamp=reclusteringTimestamp)

        #Reactivate trapgroup
        trapgroup = db.session.query(Trapgroup).get(trapgroup_id)

        if trapgroup.queueing:
            trapgroup.queueing = False
            db.session.commit()
            unknock_cluster.apply_async(kwargs={'image_id':int(rootImageID), 'label_id':None, 'user_id':current_user_id, 'task_id':task_id})
        else:
            task = db.session.query(Task).get(task_id)
            if task.status == 'PROGRESS':
                re_evaluate_trapgroup_examined(trapgroup_id,task_id)
            trapgroup = db.session.query(Trapgroup).get(trapgroup_id)
            trapgroup.active = True
            trapgroup.processing = False
            GLOBALS.redisClient.lrem('trapgroups_'+str(trapgroup.survey_id),0,trapgroup.id)
            GLOBALS.redisClient.rpush('trapgroups_'+str(trapgroup.survey_id),trapgroup.id)                 
            db.session.commit()

        if Config.DEBUGGING: app.logger.info('Completed finish_knockdown for image ' + str(rootImageID))

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return ''

@celery.task(bind=True,max_retries=5,ignore_result=True)
def unknock_cluster(self,image_id, label_id, user_id, task_id):
    '''
    Celery task for undoing the effects of marking a cluster as knocked down.

        Parameters:
            image_id (int): The earliest image of the camera in the cluster that is knocked down
            label_id (int): The label the cluster should be marked with instead
            user_id (int): The user who is undoing the knockdown
            task_id (int): The task for which this action is taking place
    '''
    
    try:
        if Config.DEBUGGING: app.logger.info('Started unknock_cluster for cluster ' + str(image_id))

        image = db.session.query(Image).get(image_id)
        downLabel = db.session.query(Label).get(GLOBALS.knocked_id)
        cluster = db.session.query(Cluster).join(Image,Cluster.images).filter(Cluster.task_id==task_id).filter(Image.id==image_id).filter(Cluster.labels.contains(downLabel)).first()
        trapgroup = image.camera.trapgroup
        trapgroup_id = trapgroup.id

        #Checkout tg
        trapgroup.processing = True
        trapgroup.active = False
        trapgroup.user_id = None
        db.session.commit()

        # this ensures indempotency
        if cluster:
            cluster.labels = []
            cluster.user_id = None
            cluster.timestamp = None

            labelgroupsSQ = db.session.query(Labelgroup.id)\
                                        .join(Detection)\
                                        .join(Image)\
                                        .join(Cluster,Image.clusters)\
                                        .filter(Cluster.id==cluster.id)\
                                        .filter(Labelgroup.task_id==task_id)\
                                        .subquery()

            db.session.query(detectionLabels).filter(detectionLabels.c.labelgroup_id.in_(select(labelgroupsSQ.c.id))).delete(synchronize_session=False)
            db.session.commit()

        # kick off reclustering
        prepTask(task_id=task_id,trapgroup_ids=[trapgroup_id],bypass_update_statuses=True)

        #Add label to original cluster
        if label_id != None:
            rootImage = db.session.query(Image).get(image_id)
            cluster = db.session.query(Cluster).filter(Cluster.task_id == task_id).filter(Cluster.images.contains(rootImage)).first()

            if int(label_id) != GLOBALS.wrong_id:
                label = db.session.query(Label).get(int(label_id))
                cluster.labels = [label]

                labelgroup_ids = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .filter(Cluster.id==cluster.id)\
                                .filter(Labelgroup.task_id==task_id)\
                                .distinct().all()]
                for chunk in chunker(labelgroup_ids,1000):
                    db.session.query(detectionLabels).filter(detectionLabels.c.labelgroup_id.in_(chunk)).delete(synchronize_session=False)
                    insert_values = [{'labelgroup_id': labelgroup_id, 'label_id': label_id} for labelgroup_id in chunk]
                    db.session.execute(insert(detectionLabels), insert_values)
            else: 
                cluster.labels = []

                labelgroupsSQ = db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .filter(Cluster.id==cluster.id)\
                                .filter(Labelgroup.task_id==task_id)\
                                .subquery()

                db.session.query(detectionLabels).filter(detectionLabels.c.labelgroup_id.in_(select(labelgroupsSQ.c.id))).delete(synchronize_session=False)

            cluster.user_id = int(user_id)
            cluster.timestamp = datetime.utcnow()
            db.session.commit()

        #reactivate trapgroup
        trapgroup = db.session.query(Trapgroup).get(trapgroup_id)
        
        if trapgroup.queueing:
            trapgroup.queueing = False
            finish_knockdown.apply_async(kwargs={'rootImageID':image_id, 'task':task_id, 'current_user_id':user_id})

        else:
            trapgroup.active = True
            trapgroup.processing = False

            task = db.session.query(Task).get(task_id)
            if task.status=='PROGRESS':
                re_evaluate_trapgroup_examined(trapgroup_id,task_id)

            elif task.status=='Processing':
                # task is in wrap up after knockdown analysis. Check for work and launch if needed else free task
                queueing = db.session.query(Trapgroup).filter(Trapgroup.survey_id==task.survey_id).filter(Trapgroup.queueing==True).count()
                processing = db.session.query(Trapgroup).filter(Trapgroup.survey_id==task.survey_id).filter(Trapgroup.processing==True).count()

                if not queueing and not processing:
                    
                    sq = db.session.query(Cluster) \
                    .join(Image, Cluster.images) \
                    .join(Camera) \
                    .join(Trapgroup) \
                    .join(Detection)

                    sq = taggingLevelSQ(sq,'-1',False,int(task_id))

                    cluster_count = sq.filter(Cluster.task_id == int(task_id)) \
                                            .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                                            .filter(Detection.static == False) \
                                            .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                                            .distinct().count()
                    
                    if cluster_count:
                        task.tagging_level = '-1'
                        task.is_bounding = False
                        task.init_complete = False
                        task.status = 'PENDING'
                        task.survey.status = 'Launched'
                        db.session.commit()
                        launch_task.apply_async(kwargs={'task_id':task_id})
                    
                    else:
                        updateAllStatuses(task_id)
                        task = db.session.query(Task).get(task_id)
                        task.status = 'Ready'

        db.session.commit()

        if Config.DEBUGGING: app.logger.info('Completed unknock_cluster for cluster ' + str(image_id))

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return None

# @celery.task(bind=True,max_retries=5)
# def classifyTask(self,task,reClusters=None,trapgroup_ids=None):
#     '''
#     Auto-classifies and labels the species contained in each cluster of a specified task, based on the species selected by the user. Can be given a specific subset of 
#     clusters to classify.
#     '''
    
#     try:
#         app.logger.info('Classifying task '+str(task))

#         if type(task) == int:
#             task = db.session.query(Task).get(task)

#         admin = db.session.query(User).filter(User.username == 'Admin').first()
#         parentLabel = task.parent_classification
#         survey_id = task.survey_id
#         classifier_id = db.session.query(Classifier.id).join(Survey).join(Task).filter(Task.id==task.id).first()[0]
#         dataType = db.session.query(Survey.type).join(Task).filter(Task.id==task.id).first()[0]

#         api_check = db.session.query(Detection).join(Image).join(Camera).join(Trapgroup).filter(Trapgroup.survey_id==survey_id).filter(Detection.source=='api').first()
#         if api_check:
#             #Handle API added labels
#             api_user = db.session.query(User).filter(User.username == 'API').first()
#             api_clusters = db.session.query(Cluster)\
#                                     .join(Image,Cluster.images)\
#                                     .join(Detection)\
#                                     .join(Labelgroup)\
#                                     .filter(Labelgroup.task==task)\
#                                     .filter(Labelgroup.labels.any())\
#                                     .filter(Cluster.task==task)\
#                                     .filter(Detection.source=='api')\
#                                     .filter(Detection.static==False)\
#                                     .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
#                                     .filter(~Cluster.labels.any())\

#             if trapgroup_ids: api_clusters = api_clusters.join(Camera).filter(Camera.trapgroup_id.in_(trapgroup_ids))
#             if reClusters: api_clusters = api_clusters.filter(Cluster.id.in_(reClusters))

#             api_clusters = api_clusters.distinct().all()

#             for cluster in api_clusters:
#                 labels = db.session.query(Label).join(Labelgroup, Label.labelgroups).join(Detection).join(Image).filter(Image.clusters.contains(cluster)).filter(Labelgroup.task==task).filter(or_(Label.task==task,Label.task==None)).distinct().all()
#                 for label in labels:
#                     if label not in cluster.labels: 
#                         cluster.labels.append(label)
#                         cluster.user_id = api_user.id
#                         cluster.timestamp = datetime.utcnow()


#         totalDetSQ = db.session.query(Cluster.id.label('clusID'), func.count(distinct(Detection.id)).label('detCountTotal')) \
#                                 .join(Image, Cluster.images) \
#                                 .join(Detection) \
#                                 .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
#                                 .filter(Detection.static == False) \
#                                 .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
#                                 .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType])\
#                                 .filter(Cluster.task==task) \
#                                 .group_by(Cluster.id).subquery()

#         parentGroupings = {}
#         labelGroupings = db.session.query(Label).join(Translation).filter(Translation.task==task).filter(Translation.auto_classify==True).distinct().all()
#         for label in labelGroupings:
#             classifications = [r[0] for r in db.session.query(Translation.classification).filter(Translation.task==task).filter(Translation.auto_classify==True).filter(Translation.label_id==label.id).all()]
#             if parentLabel:
#                 if label.parent_id != None:
#                     label = label.parent
#             if label not in parentGroupings.keys():
#                 parentGroupings[label] = classifications
#             else:
#                 parentGroupings[label].extend(classifications)

#         if Config.DEBUGGING: app.logger.info('Groupings prepped for task '+str(task))

#         for species in parentGroupings:

#             detCountSQ = db.session.query(Cluster.id.label('clusID'), func.count(distinct(Detection.id)).label('detCount')) \
#                                 .join(Image, Cluster.images) \
#                                 .join(Detection) \
#                                 .join(ClassificationLabel,ClassificationLabel.classification==Detection.classification) \
#                                 .filter(ClassificationLabel.classifier_id==classifier_id) \
#                                 .filter(Detection.class_score>ClassificationLabel.threshold) \
#                                 .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
#                                 .filter(Detection.static == False) \
#                                 .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
#                                 .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType])\
#                                 .filter(Detection.classification.in_(parentGroupings[species])) \
#                                 .filter(Cluster.task==task) \
#                                 .group_by(Cluster.id).subquery()

#             # detCountSQ = db.session.query(Cluster.id.label('clusID'), func.count(distinct(Detection.id)).label('detCount')) \
#             #                     .join(Image, Cluster.images) \
#             #                     .join(Camera)\
#             #                     .join(Trapgroup)\
#             #                     .join(Survey)\
#             #                     .join(Classifier)\
#             #                     .join(Detection) \
#             #                     .filter(Detection.class_score>Classifier.threshold) \
#             #                     .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
#             #                     .filter(Detection.static == False) \
#             #                     .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
#             #                     .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.DET_AREA)\
#             #                     .filter(Detection.classification.in_(parentGroupings[species])) \
#             #                     .filter(Cluster.task==task) \
#             #                     .group_by(Cluster.id).subquery()

#             detRatioSQ = db.session.query(Cluster.id.label('clusID'), (detCountSQ.c.detCount/totalDetSQ.c.detCountTotal).label('detRatio')) \
#                                 .join(detCountSQ, detCountSQ.c.clusID==Cluster.id) \
#                                 .join(totalDetSQ, totalDetSQ.c.clusID==Cluster.id) \
#                                 .filter(Cluster.task==task) \
#                                 .subquery()

#             clusters = db.session.query(Cluster) \
#                                 .join(detCountSQ, detCountSQ.c.clusID==Cluster.id) \
#                                 .join(detRatioSQ, detRatioSQ.c.clusID==Cluster.id) \
#                                 .filter(Cluster.task==task)\
#                                 .filter(or_(Cluster.user_id==None, Cluster.user_id==admin.id))
                                
#             if dataType == 'trails':
#                 clusters = clusters.filter(detCountSQ.c.detCount >= Config.CLUSTER_DET_COUNT['trails']).filter(detRatioSQ.c.detRatio > Config.DET_RATIO['trails'])
#             else:
#                 clusters = clusters.filter(
#                                 or_(
#                                     and_(
#                                         detCountSQ.c.detCount >= Config.CLUSTER_DET_COUNT['trails'],
#                                         detRatioSQ.c.detRatio > Config.DET_RATIO['trails']),
#                                     and_(
#                                         detCountSQ.c.detCount >= Config.CLUSTER_DET_COUNT[dataType],
#                                         detRatioSQ.c.detRatio > Config.DET_RATIO[dataType])
#                                 ))

#             if trapgroup_ids: clusters = clusters.join(Image,Cluster.images).join(Camera).filter(Camera.trapgroup_id.in_(trapgroup_ids))
#             if reClusters: clusters = clusters.filter(Cluster.id.in_(reClusters))

#             clusters = clusters.distinct().all()

#             # for chunk in chunker(clusters,1000):
#             for cluster in clusters:
#                 if species not in cluster.labels: cluster.labels.append(species)
#                 cluster.user_id = admin.id
#                 cluster.timestamp = datetime.utcnow()

#                 labelgroups = db.session.query(Labelgroup).join(Detection).join(Image).filter(Image.clusters.contains(cluster)).filter(Labelgroup.task==task).all()
#                 for labelgroup in labelgroups:
#                     if species not in labelgroup.labels: labelgroup.labels.append(species)
        
#         db.session.commit()
#         app.logger.info('Finished classifying task '+str(task))

#     except Exception as exc:
#         app.logger.info(' ')
#         app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
#         app.logger.info(traceback.format_exc())
#         app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
#         app.logger.info(' ')
#         self.retry(exc=exc, countdown= retryTime(self.request.retries))

#     finally:
#         db.session.remove()

#     return True


@celery.task(bind=True,max_retries=5)
def classifyTask(self,task,reClusters=None,trapgroup_ids=None):
    '''
    Auto-classifies and labels the species contained in each cluster of a specified task, based on the species selected by the user. Can be given a specific subset of 
    clusters to classify.
    '''
    
    try:
        app.logger.info('Classifying task '+str(task))

        if type(task) == int:
            task = db.session.query(Task).get(task)

        admin = db.session.query(User).filter(User.username == 'Admin').first()
        parentLabel = task.parent_classification
        survey_id = task.survey_id
        classifier_id = db.session.query(Classifier.id).join(Survey).join(Task).filter(Task.id==task.id).first()[0]
        dataType = db.session.query(Survey.type).join(Task).filter(Task.id==task.id).first()[0]

        api_check = db.session.query(Detection).join(Image).join(Camera).join(Trapgroup).filter(Trapgroup.survey_id==survey_id).filter(Detection.source=='api').first()
        if api_check:
            #Handle API added labels
            api_user = db.session.query(User).filter(User.username == 'API').first()
            api_clusters = db.session.query(Cluster)\
                                    .join(Image,Cluster.images)\
                                    .join(Detection)\
                                    .join(Labelgroup)\
                                    .filter(Labelgroup.task==task)\
                                    .filter(Labelgroup.labels.any())\
                                    .filter(Cluster.task==task)\
                                    .filter(Detection.source=='api')\
                                    .filter(Detection.static==False)\
                                    .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
                                    .filter(~Cluster.labels.any())\

            if trapgroup_ids: api_clusters = api_clusters.join(Camera).filter(Camera.trapgroup_id.in_(trapgroup_ids))
            if reClusters: api_clusters = api_clusters.filter(Cluster.id.in_(reClusters))

            api_clusters = api_clusters.distinct().all()

            for cluster in api_clusters:
                labels = db.session.query(Label).join(Labelgroup, Label.labelgroups).join(Detection).join(Image).filter(Image.clusters.contains(cluster)).filter(Labelgroup.task==task).filter(or_(Label.task==task,Label.task==None)).distinct().all()
                for label in labels:
                    if label not in cluster.labels: 
                        cluster.labels.append(label)
                        cluster.user_id = api_user.id
                        cluster.timestamp = datetime.utcnow()


        totalDetSQ = db.session.query(Cluster.id.label('clusID'), func.count(distinct(Detection.id)).label('detCountTotal')) \
                                .join(images, images.c.cluster_id==Cluster.id)\
                                .join(Detection, Detection.image_id==images.c.image_id) \
                                .filter(Cluster.task_id==task.id) \
                                .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                                .filter(Detection.static == False) \
                                .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                                .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType])\
                                .group_by(Cluster.id).subquery()

        parentGroupings = {}
        labelGroupings = db.session.query(Label).join(Translation).filter(Translation.task==task).filter(Translation.auto_classify==True).distinct().all()
        for label in labelGroupings:
            classifications = [r[0] for r in db.session.query(Translation.classification).filter(Translation.task==task).filter(Translation.auto_classify==True).filter(Translation.label_id==label.id).all()]
            if parentLabel:
                if label.parent_id != None:
                    label = label.parent
            if label not in parentGroupings.keys():
                parentGroupings[label] = classifications
            else:
                parentGroupings[label].extend(classifications)

        thresholds = db.session.query(ClassificationLabel.classification, ClassificationLabel.threshold).filter(ClassificationLabel.classifier_id==classifier_id).distinct().all()
        thresholds = {r[0]: r[1] for r in thresholds}

        if Config.DEBUGGING: app.logger.info('Groupings prepped for task '+str(task))

        for species in parentGroupings:
            species_thresholds = [(c, thresholds[c]) for c in parentGroupings[species] if c in thresholds]
            if not species_thresholds: continue
            if Config.DEBUGGING: app.logger.info('Classification for the following species: {}'.format(', '.join([c for c, t in species_thresholds])))

            detCountSQ = db.session.query(Cluster.id.label('clusID'), func.count(distinct(Detection.id)).label('detCount')) \
                                .join(images, images.c.cluster_id==Cluster.id) \
                                .join(Detection, Detection.image_id==images.c.image_id) \
                                .filter(Cluster.task_id==task.id) \
                                .filter(or_(*[and_(Detection.classification==c, Detection.class_score>t) for c, t in species_thresholds])) \
                                .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                                .filter(Detection.static == False) \
                                .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                                .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType]) \
                                .group_by(Cluster.id).subquery()

            ratio = detCountSQ.c.detCount / totalDetSQ.c.detCountTotal

            clusters = db.session.query(Cluster.id) \
                                .join(detCountSQ, detCountSQ.c.clusID==Cluster.id) \
                                .join(totalDetSQ, totalDetSQ.c.clusID==Cluster.id) \
                                .filter(Cluster.task_id==task.id)\
                                .filter(or_(Cluster.user_id==None, Cluster.user_id==admin.id))\
                                .filter(~Cluster.labels.any(Label.id==species.id))
                                
            if dataType == 'trails':
                clusters = clusters.filter(detCountSQ.c.detCount >= Config.CLUSTER_DET_COUNT['trails']).filter(ratio > Config.DET_RATIO['trails'])
            else:
                clusters = clusters.filter(
                                or_(
                                    and_(
                                        detCountSQ.c.detCount >= Config.CLUSTER_DET_COUNT['trails'],
                                        ratio > Config.DET_RATIO['trails']),
                                    and_(
                                        detCountSQ.c.detCount >= Config.CLUSTER_DET_COUNT[dataType],
                                        ratio > Config.DET_RATIO[dataType])
                                ))

            if trapgroup_ids: clusters = clusters.join(Image,Cluster.images).join(Camera).filter(Camera.trapgroup_id.in_(trapgroup_ids))
            if reClusters: clusters = clusters.filter(Cluster.id.in_(reClusters))

            clusters = [r[0] for r in clusters.distinct().all()]
            
            for chunk in chunker(clusters,1000):

                insert_values = []
                for cluster_id in chunk:
                    insert_values.append({
                        'cluster_id': cluster_id,
                        'label_id': species.id
                    })
                db.session.execute(insert(labelstable), insert_values)

                update_values = []
                date = datetime.utcnow()
                for cluster_id in chunk:
                    update_values.append({
                        'id': cluster_id,
                        'user_id': admin.id,
                        'timestamp': date
                    })
                if update_values:
                    db.session.bulk_update_mappings(Cluster, update_values)

                labelgroups = [r[0] for r in db.session.query(Labelgroup.id) \
                                .join(Detection) \
                                .join(images, images.c.image_id==Detection.image_id) \
                                .join(Cluster, images.c.cluster_id==Cluster.id) \
                                .filter(Cluster.task_id==task.id) \
                                .filter(Cluster.id.in_(chunk)) \
                                .filter(Labelgroup.task_id==task.id) \
                                .filter(~Labelgroup.labels.any(Label.id==species.id)) \
                                .distinct().all()]

                insert_values = []
                for labelgroup_id in labelgroups:
                    insert_values.append({
                        'labelgroup_id': labelgroup_id,
                        'label_id': species.id
                    })
                db.session.execute(insert(detectionLabels), insert_values)
            
                db.session.commit()
        
        db.session.commit()
        app.logger.info('Finished classifying task '+str(task))

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

def update_label_ids():
    ''' Updates the default label IDs in the globals. '''

    try:
        nothing = db.session.query(Label).filter(Label.description=='Nothing').first()
        knockdown = db.session.query(Label).filter(Label.description=='Knocked Down').first()
        vehicles = db.session.query(Label).filter(Label.description=='Vehicles/Humans/Livestock').first()
        unknown = db.session.query(Label).filter(Label.description=='Unknown').first()
        wrong = db.session.query(Label).filter(Label.description=='Wrong').first()
        remove_false_detections = db.session.query(Label).filter(Label.description=='Remove False Detections').first()
        mask_area = db.session.query(Label).filter(Label.description=='Mask Area').first()

        GLOBALS.nothing_id = nothing.id
        GLOBALS.knocked_id = knockdown.id
        GLOBALS.vhl_id = vehicles.id
        GLOBALS.unknown_id = unknown.id
        GLOBALS.wrong_id = wrong.id
        GLOBALS.remove_false_detections_id = remove_false_detections.id
        GLOBALS.mask_area_id = mask_area.id
        app.logger.info('Global label IDs updated')

    except:
        pass

    finally:
        db.session.remove()

    return True

@celery.task(bind=True,max_retries=5,ignore_result=True)
def splitClusterAndUnknock(self,oldClusterID, SplitPoint):
    '''
    Celery task that splits a knocked-down cluster at a specified index point, and performs unknock_cluster on the second half.

        Parameters:
            oldClusterID (int): The ID number of the cluster being processed
            SplitPoint (int): The index at which the cluster should be split
    '''
    
    try:
        oldCluster = db.session.query(Cluster).get(oldClusterID)
        task_id = oldCluster.task_id
        downLabel = db.session.query(Label).get(GLOBALS.knocked_id)
        newCluster = Cluster(task_id=task_id, timestamp = datetime.utcnow(), labels=[downLabel])
        db.session.add(newCluster)
        images = db.session.query(Image).filter(Image.corrected_timestamp!=None).filter(Image.clusters.contains(oldCluster)).order_by(Image.corrected_timestamp).all()

        newCluster.images = images[SplitPoint:]
        oldCluster.images = images[:SplitPoint]

        # from app.functions.imports import classifyCluster
        # newCluster.classification = classifyCluster(newCluster)
        # oldCluster.classification = classifyCluster(oldCluster)
        db.session.commit()

        unknock_cluster.apply_async(kwargs={'image_id':images[SplitPoint].id, 'label_id':None, 'user_id':None, 'task_id':task_id})

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return ''

def randomString(stringLength=10):
    """Generate a random string of fixed length """

    letters = string.ascii_letters + string.digits
    return ''.join(random.choice(letters) for i in range(stringLength))

def retryTime(retries):
    '''Returns the jittered exponential-backed-off retry time based on the specified number of retries.'''

    countdown = int(60*4**(random.uniform(retries-0.5,retries+0.5)))
    if countdown > 3600: countdown=3600
    return countdown

def createTurkcodes(number_of_workers, task_id, session):
    '''Creates requested number of turkcodes (jobs) for the specified task'''
    
    user_ids = []
    for n in range(number_of_workers):
        user_ids.append(randomString(24))

    turkcodes = []
    checks = [r[0] for r in session.query(Turkcode.code).filter(Turkcode.code.in_(user_ids)).all()]
    for user_id in user_ids:
        if user_id not in checks:
            turkcode = Turkcode(code=user_id, task_id=task_id, active=True)
            session.add(turkcode)
            turkcodes.append({'user_id':user_id})
            GLOBALS.redisClient.sadd('job_pool_'+str(task_id),turkcode.code)

    return turkcodes

def deleteTurkcodes(number_of_jobs, task_id):
    '''Deletes the specified number of turkcodes (jobs) for the specified task'''
    
    # if not populateMutex(int(task_id)): return False

    session = db.session()
    for n in range(number_of_jobs):
        code = GLOBALS.redisClient.spop('job_pool_'+str(task_id))
        if code:
            turkcode = session.query(Turkcode).filter(Turkcode.code==code).first()
            session.delete(turkcode)
    session.commit()
    session.close()

    return True

@celery.task(bind=True,max_retries=5,ignore_result=True)
def updateAllStatuses(self,task_id,status=False):
    '''Updates the completion status of all parent labels of a specified task.'''

    try:
        updateTaskCompletionStatus(task_id)
        updateLabelCompletionStatus(task_id)
        updateIndividualIdStatus(task_id)
        updateEarthRanger(task_id)

        if status:
            task = db.session.query(Task).get(task_id)
            task.status = 'Ready'
            db.session.commit()

        try:
            GLOBALS.redisClient.delete('updateAllStatuses_'+str(task_id))
            GLOBALS.redisClient.srem('tasks_to_update_status',task_id)
        except:
            pass

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

def updateLabelCompletionStatus(task_id):
    '''Updates the completion status of all parent labels of a specified task.'''

    task = db.session.query(Task).get(task_id)

    label_counts = db.session.query(
                            detectionLabels.c.label_id,
                            func.count(distinct(Cluster.id)),                                                    # cluster_count
                            func.count(distinct(case((detectionTags.c.labelgroup_id==None, Cluster.id)))),      # info_tag_count
                            func.count(distinct(Image.id)),                                                      # image_count
                            func.count(distinct(Labelgroup.id)),                                                 # sighting_count
                            func.count(distinct(case((Labelgroup.checked==False, Labelgroup.id)))),              # bounding_count
                            func.count(distinct(case((Detection.distance!=None, Labelgroup.id))))                # distance_count
                        )\
                        .join(Labelgroup, detectionLabels.c.labelgroup_id==Labelgroup.id)\
                        .join(Detection)\
                        .join(Image)\
                        .join(Cluster, Image.clusters)\
                        .outerjoin(detectionTags, detectionTags.c.labelgroup_id==Labelgroup.id)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Cluster.task_id==task_id)\
                        .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                        .filter(Detection.static==False)\
                        .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
                        .group_by(detectionLabels.c.label_id)\
                        .all()

    label_counts = {r[0]: r[1:] for r in label_counts}
    for label in task.labels:
        counts = label_counts.get(label.id, [0,0,0,0,0,0])
        label.cluster_count = counts[0]
        label.info_tag_count = counts[1]
        label.image_count = counts[2]
        label.sighting_count = counts[3]
        label.bounding_count = counts[4]
        label.distance_count = counts[5]
        if label.cluster_count == 0:
            label.complete = True
        else:
            label.complete = False
    
    db.session.commit()

    #Also update the number of clusters requiring a classification check
    task = db.session.query(Task).get(task_id)

    count = db.session.query(Cluster.id).filter(Cluster.task_id==task_id)
    count = taggingLevelSQ(count,'-3',False,task_id)
    task.class_check_count = count.distinct().count()

    count = db.session.query(Cluster).filter(Cluster.task_id==task_id)
    count = taggingLevelSQ(count,'-8',False,task_id)
    task.related_check_count = count.distinct().count()

    db.session.commit()

    return True

def resolve_abandoned_jobs(abandoned_jobs,session=None):
    '''Cleans up jobs that have been abandoned.'''

    if session==None:
        session = db.session()
    
    for item in abandoned_jobs:
        user = item[0]
        task = item[1]

        # if ('-4' in task.tagging_level) and (task.survey.status=='indprocessing'):
        #     if Config.DEBUGGING: app.logger.info('Triggering individual similarity calculation for user {}'.format(user.parent.username))
        #     from app.functions.individualID import calculate_individual_similarities
        #     calculate_individual_similarities.delay(task_id=task.id,species=re.split(',',task.tagging_level)[1],user_ids=[user.id])
        
        if '-5' in task.tagging_level:
            #flush allocations
            userIndividuals = [int(r.decode()) for r in GLOBALS.redisClient.lrange('user_individuals_'+str(user.id),0,-1)]
            for userIndividual in userIndividuals:
                GLOBALS.redisClient.srem('active_individuals_'+str(task.id),userIndividual)
            GLOBALS.redisClient.delete('user_individuals_'+str(user.id))

            userIndSims = [int(r.decode()) for r in GLOBALS.redisClient.lrange('user_indsims_'+str(user.id),0,-1)]
            for userIndSim in userIndSims:
                GLOBALS.redisClient.srem('active_indsims_'+str(task.id),userIndSim)
            GLOBALS.redisClient.delete('user_indsims_'+str(user.id))

        else:
            for trapgroup in user.trapgroup:
                trapgroup.user_id = None
                if trapgroup.active:
                    GLOBALS.redisClient.lrem('trapgroups_'+str(task.survey_id),0,trapgroup.id)
                    GLOBALS.redisClient.rpush('trapgroups_'+str(task.survey_id),trapgroup.id)

        # user.trapgroup = []
        # user.passed = 'cFalse'
        GLOBALS.redisClient.srem('active_jobs_'+str(task.id),user.turkcode[0].code)

        GLOBALS.redisClient.delete('clusters_allocated_'+str(user.id))

        # if task.id in GLOBALS.mutex.keys():
        #     GLOBALS.mutex[task.id]['user'].pop(user.id, None)
            
    # session.commit()

    return True

def coordinateDistance(lat1,lon1,lat2,lon2):
    '''Returns the distance (km) between two coordinate points (km).'''

    try:
        a = math.sin(math.radians(lat2-lat1)/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(math.radians(lon2-lon1)/2)**2    
        distance = 6371 * 2 * math.atan2(a**0.5, (1-a)**0.5)
    except:
        distance = 0
    
    return distance

def checkForIdWork(task_ids,label,theshold):
    '''Returns the number of individuals that need to be examined during inter-cluster indentification for the specified task and label.'''

    OtherIndividual = alias(Individual)
    if theshold=='-1': theshold=0 #theshold=Config.SIMILARITY_SCORE

    relevant_detections = db.session.query(Detection)\
                                    .join(Image)\
                                    .join(Camera)\
                                    .join(Trapgroup)\
                                    .join(Survey)\
                                    .join(Task)\
                                    .filter(Task.id.in_(task_ids))\
                                    .subquery()
    
    relevant_individuals = db.session.query(Individual)\
                                    .join(Detection,Individual.detections)\
                                    .join(relevant_detections,relevant_detections.c.id==Detection.id)\
                                    .filter(Individual.species==label)\
                                    .filter(Individual.active==True)\
                                    .filter(Individual.name!='unidentifiable')\
                                    .subquery()
    
    relevant_individuals2 = db.session.query(Individual)\
                                    .join(Detection,Individual.detections)\
                                    .join(relevant_detections,relevant_detections.c.id==Detection.id)\
                                    .filter(Individual.species==label)\
                                    .filter(Individual.active==True)\
                                    .filter(Individual.name!='unidentifiable')\
                                    .subquery()

    sq1 = db.session.query(Individual.id.label('indID1'))\
                    .join(IndSimilarity,IndSimilarity.individual_1==Individual.id)\
                    .join(OtherIndividual,OtherIndividual.c.id==IndSimilarity.individual_2)\
                    .join(relevant_individuals,relevant_individuals.c.id==Individual.id)\
                    .join(relevant_individuals2,relevant_individuals2.c.id==OtherIndividual.c.id)\
                    .filter(IndSimilarity.score>=theshold)\
                    .filter(IndSimilarity.skipped==False)\
                    .group_by(Individual.id)\
                    .subquery()

    sq2 = db.session.query(Individual.id.label('indID2'))\
                    .join(IndSimilarity,IndSimilarity.individual_2==Individual.id)\
                    .join(OtherIndividual,OtherIndividual.c.id==IndSimilarity.individual_1)\
                    .join(relevant_individuals,relevant_individuals.c.id==Individual.id)\
                    .join(relevant_individuals2,relevant_individuals2.c.id==OtherIndividual.c.id)\
                    .filter(IndSimilarity.score>=theshold)\
                    .filter(IndSimilarity.skipped==False)\
                    .group_by(Individual.id)\
                    .subquery()

    num_individuals = db.session.query(Individual)\
                    .join(Task,Individual.tasks)\
                    .outerjoin(sq1,sq1.c.indID1==Individual.id)\
                    .outerjoin(sq2,sq2.c.indID2==Individual.id)\
                    .filter(Task.id.in_(task_ids))\
                    .filter(or_(sq1.c.indID1!=None, sq2.c.indID2!=None))\
                    .distinct().count()

    return num_individuals

def delete_images_from_s3(surveyName,folder):
    '''Deletes all images from a specified survey in the given AWS S3 folder.'''

    prefix = folder + '/' + surveyName + '/'
    s3 = boto3.resource('s3')
    bucket = s3.Bucket(Config.BUCKET)
    bucket.objects.filter(Prefix=prefix).delete()
    return True

def getChildList(label,task_id):
    '''Returns a list of all child label IDs for the specified label for the specified task.'''

    children = db.session.query(Label).filter(Label.parent_id==label.id).filter(Label.task_id==task_id).all()
    label_list = []
    for lab in children:
        label_list.append(lab.id)
        if db.session.query(Label).filter(Label.parent_id==lab.id).filter(Label.task_id==task_id).first():
            label_list.extend(getChildList(lab,task_id))
    return label_list

def getChildNameList(label,task_id):
    '''Returns a list of all child label descriptions for the specified label for the specified task.'''

    children = db.session.query(Label).filter(Label.parent_id==label.id).filter(Label.task_id==task_id).all()
    label_list = []
    for lab in children:
        label_list.append(lab.description)
        if db.session.query(Label).filter(Label.parent_id==lab.id).filter(Label.task_id==task_id).first():
            label_list.extend(getChildList(lab,task_id))
    return label_list

def addChildLabs(task_id,label,labels):
    '''Adds all the children labels of the specified label to the supplied list. The modified list is returned.'''
    
    labels.append(label)
    children = db.session.query(Label).filter(Label.task_id==task_id).filter(Label.parent_id==label.id).all()
    for child in children:
        labels = addChildLabs(task_id,child,labels)
    return labels

def send_email(subject, recipients, text_body, html_body, sender=Config.MAIL_USERNAME, cc=None):
    '''Sends an email with the specified self-explanatory characteristics.'''

    msg = Message(
            subject=subject,
            sender=sender,
            recipients=recipients,
            cc=cc
        )
    msg.body = text_body
    msg.html = html_body
    mail.send(msg)

def send_enquiry_email(organisation,email,description,name):
    '''Sends an email to the administrator to let them know about an enquiry to the system.'''
    
    token = jwt.encode(
            {'organisation': organisation, 'email': email, 'name': name},
            app.config['SECRET_KEY'], algorithm='HS256')

    url = 'https://'+Config.DNS+'/createAccount/'+token

    send_email('[TrapTagger] New Enquiry',
               recipients=[Config.MONITORED_EMAIL_ADDRESS],
               text_body=render_template('email/enquiry.txt',
                                        name=name, organisation=organisation, email=email, description=description, url=url),
               html_body=render_template('email/enquiry.html',
                                        name=name, organisation=organisation, email=email, description=description, url=url))
    return True

def create_new_aws_user(userName):
    '''Creates the necessary AWS accounts and user profiles with the necessary permissions for the specified new user.'''

    #create IAM user
    iam = boto3.client('iam', region_name=Config.AWS_REGION)
    response = iam.create_user(
        UserName=userName
    )

    #Create access keys for user
    response = iam.create_access_key(
        UserName=userName
    )

    s3UserName = response['AccessKey']['AccessKeyId']
    s3Password = response['AccessKey']['SecretAccessKey']

    #Create folder
    GLOBALS.s3client.put_object(Bucket=Config.BUCKET, Key=userName+'/')

    #Add user to TrapTagger Admin Group
    response = iam.add_user_to_group(
        GroupName=Config.IAM_ADMIN_GROUP,
        UserName=userName
    )

    return s3UserName, s3Password

def detection_bbox_changed(detection, top, left, right, bottom, eps=1e-6):
    '''True if any bbox edge moved, including a same-size translation.'''
    return (
        abs((detection.top or 0) - top) > eps
        or abs((detection.left or 0) - left) > eps
        or abs((detection.right or 0) - right) > eps
        or abs((detection.bottom or 0) - bottom) > eps
    )

def detection_rating(image):
    '''Returns a rating of the best detection in an image for cluster-ordering purposes.'''

    runningscore = 0
    species = []
    for detection in image.detections:
        if (detection.score>Config.DETECTOR_THRESHOLDS[detection.source]) and (detection.static == False) and (detection.status not in Config.DET_IGNORE_STATUSES) and (detection.classification!=None):
            if (detection.classification.lower()!='nothing') and (detection.classification not in species):
                species.append(detection.classification)
            minDimension = min(detection.bottom - detection.top, detection.right - detection.left)
            clipcount = 1-0.225*((detection.top < 0.01) + (detection.bottom > 0.99) + (detection.left < 0.01) + (detection.right > 0.99))
            detScore = clipcount*minDimension
            if detection.classification.lower()=='nothing': detScore*0.5
            runningscore += detScore
    runningscore += 100*(len(species)-1)
    if runningscore == 0:
        runningscore = -1000
    return runningscore

def buildOrderedLabels(parent_id,task_id):
    '''Returns all child labels with a given parent ID for a specified task, in alphabetical order.'''
    
    output = []
    labels = db.session.query(Label.id, Label.description).filter(Label.task_id==task_id).filter(Label.parent_id==parent_id).order_by(Label.description).all()
    for label in labels:
        output.append(label)
        output.extend(buildOrderedLabels(label[0],task_id))
    return output

def addKids(lst, label, task_id):
    '''Adds the children of the given label to the supplied list, and returns it.'''
    
    children = db.session.query(Label).filter(Label.task_id==task_id).filter(Label.parent_id==label.id).all()
    for lab in children:
        lst.append(lab)
        if len(lab.children[:]) != 0:
            lst = addKids(lst, lab, task_id)
    return lst

def addChildToDict(childLabels,reply,task_id,useLabelIDs=False,addParent=True):
    '''Adds the child labels and their children for the specified task to the supplied dictionary.'''
    
    if useLabelIDs:
        if (len(childLabels) != 0) and (childLabels[0].parent_id!=None) and addParent:
            reply[childLabels[0].parent_id] = {}
        for label in childLabels:
            response = {}
            childLabels2 = db.session.query(Label).filter(Label.task_id==task_id).filter(Label.parent_id==label.id).order_by(Label.description).all()
            response = addChildToDict(childLabels2,response,task_id,useLabelIDs,addParent)
            reply[label.id] = response
    else:
        if (len(childLabels) != 0) and (childLabels[0].parent_id!=None) and addParent:
            reply[childLabels[0].parent.description] = {}
        for label in childLabels:
            response = {}
            childLabels2 = db.session.query(Label).filter(Label.task_id==task_id).filter(Label.parent_id==label.id).order_by(Label.description).all()
            response = addChildToDict(childLabels2,response,task_id,useLabelIDs,addParent)
            reply[label.description] = response
    return reply

def addChildLabels(names,ids,label,task_id):
    '''Appends and returns the names and IDs of the specified label for the given task.'''
    
    childLabels = db.session.query(Label).filter(Label.task_id==task_id).filter(Label.parent_id==label.id).order_by(Label.description).all()
    for lab in childLabels:
        names.append(lab.description)
        ids.append(lab.id)
        if len(lab.children[:])>0:
            names, ids = addChildLabels(names,ids,lab,task_id)

    return names, ids

def taggingLevelSQ(sq,taggingLevel,isBounding,task_id,trapgroup_id=None):
    '''Filters and returns the provided SQLAlchemy query according to the specified task's tagging level.'''

    if (taggingLevel == '-1') or (taggingLevel == '0'):
        # Initial-level tagging
        if isBounding:
            subq = db.session.query(labelstable.c.cluster_id.label('clusterID'), func.count(distinct(labelstable.c.label_id)).label('labelCount')) \
                            .join(Cluster,Cluster.id==labelstable.c.cluster_id) \
                            .filter(Cluster.task_id==task_id) \
                            .group_by(labelstable.c.cluster_id) \
                            .subquery()
            sq = sq.join(Labelgroup).join(subq, subq.c.clusterID==Cluster.id).filter(Labelgroup.task_id==task_id).filter(Labelgroup.checked==False).filter(subq.c.labelCount>1)
        else:
            sq = sq.join(Labelgroup)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(~Labelgroup.labels.any())
    elif (taggingLevel == '-2'):
        # info tagging
        sq = sq.join(Labelgroup)\
                .filter(Labelgroup.task_id==task_id)\
                .filter(Labelgroup.labels.any()) \
                .join(Label,Labelgroup.labels) \
                .filter(~Label.id.in_([GLOBALS.nothing_id,GLOBALS.knocked_id])) \
                .filter(Cluster.skipped==False)
                # .filter(~Cluster.tags.any())                                    
                # .filter(~Cluster.labels.contains(db.session.query(Label).get(GLOBALS.vhl_id))) \
    elif (taggingLevel == '-3'):
        # Classifier checking
        # downLabel = db.session.query(Label).get(GLOBALS.knocked_id)
        # classifier_id = db.session.query(Classifier.id).join(Survey).join(Task).filter(Task.id==task_id).first()[0]
        # dataType = db.session.query(Survey.type).join(Task).filter(Task.id==task_id).first()[0]

        # classificationSQ = db.session.query(Cluster.id.label('cluster_id'),Detection.classification.label('classification'),func.count(distinct(Detection.id)).label('count'))\
        #                         .join(Image,Cluster.images)\
        #                         .join(Detection)\
        #                         .join(ClassificationLabel,ClassificationLabel.classification==Detection.classification) \
        #                         .join(Translation,Translation.classification==Detection.classification)\
        #                         .filter(Translation.task_id==task_id)\
        #                         .filter(Translation.label_id!=GLOBALS.nothing_id)\
        #                         .filter(ClassificationLabel.classifier_id==classifier_id) \
        #                         .filter(Detection.class_score>ClassificationLabel.threshold) \
        #                         .filter(Cluster.task_id==task_id)\
        #                         .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
        #                         .filter(Detection.static == False) \
        #                         .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
        #                         .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType])

        # if trapgroup_id: classificationSQ = classificationSQ.join(Camera).filter(Camera.trapgroup_id==trapgroup_id)
        # classificationSQ = classificationSQ.group_by(Cluster.id,Detection.classification).subquery()

        # clusterDetCountSQ = db.session.query(Cluster.id.label('cluster_id'),func.count(Detection.id).label('count'))\
        #                         .join(Image,Cluster.images)\
        #                         .join(Detection)\
        #                         .filter(Cluster.task_id==task_id)\
        #                         .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
        #                         .filter(Detection.static == False) \
        #                         .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
        #                         .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType])

        # if trapgroup_id: clusterDetCountSQ = clusterDetCountSQ.join(Camera).filter(Camera.trapgroup_id==trapgroup_id)
        # clusterDetCountSQ = clusterDetCountSQ.group_by(Cluster.id).subquery()

        # labelstableSQ = db.session.query(labelstable.c.cluster_id.label('cluster_id'),Translation.classification.label('classification'))\
        #                         .join(Translation,Translation.label_id==labelstable.c.label_id)\
        #                         .join(Cluster,Cluster.id==labelstable.c.cluster_id)\
        #                         .filter(Cluster.task_id==task_id)\
        #                         .filter(Translation.task_id==task_id)\
        #                         .subquery()

        # sq = sq.join(clusterDetCountSQ,clusterDetCountSQ.c.cluster_id==Cluster.id)\
        #                         .join(classificationSQ,classificationSQ.c.cluster_id==Cluster.id)\
        #                         .outerjoin(labelstableSQ,and_(labelstableSQ.c.cluster_id==Cluster.id,labelstableSQ.c.classification==classificationSQ.c.classification))\
        #                         .filter((classificationSQ.c.count/clusterDetCountSQ.c.count)>Config.MIN_CLASSIFICATION_RATIO[dataType])\
        #                         .filter(classificationSQ.c.count>1)\
        #                         .filter(labelstableSQ.c.classification==None)\
        #                         .filter(~Cluster.labels.contains(downLabel))

        classifier_id, dataType = db.session.query(Classifier.id, Survey.type).join(Survey).join(Task).filter(Task.id==task_id).first()
        validClassifications = db.session.query(Translation.classification)\
                                .filter(Translation.task_id==task_id)\
                                .filter(Translation.label_id!=GLOBALS.nothing_id)\
                                .distinct()
        class_ok = and_(
            ClassificationLabel.id!=None,
            Detection.class_score>ClassificationLabel.threshold,
            Detection.classification.in_(validClassifications)
        )
        detSQ = rDets(db.session.query(
                                Cluster.id.label('cluster_id'),
                                Detection.classification.label('classification'),
                                func.count(case((class_ok, Detection.id))).label('class_count'),
                                func.count(Detection.id).label('det_count')
                            )\
                            .join(Image,Cluster.images)\
                            .join(Detection)\
                            .outerjoin(ClassificationLabel,and_(ClassificationLabel.classification==Detection.classification,ClassificationLabel.classifier_id==classifier_id))\
                            .filter(Cluster.task_id==task_id)\
                            .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType]))
        if trapgroup_id: detSQ = detSQ.join(Camera).filter(Camera.trapgroup_id==trapgroup_id)
        detSQ = detSQ.group_by(Cluster.id,Detection.classification).subquery()
        # Window must run over all classification groups so the denominator stays correct
        totalsSQ = db.session.query(
                                detSQ.c.cluster_id.label('cluster_id'),
                                detSQ.c.classification.label('classification'),
                                detSQ.c.class_count.label('count'),
                                func.sum(detSQ.c.det_count).over(partition_by=detSQ.c.cluster_id).label('total_count')
                            ).subquery()
        classificationSQ = db.session.query(
                                totalsSQ.c.cluster_id.label('cluster_id'),
                                totalsSQ.c.classification.label('classification')
                            )\
                            .filter(totalsSQ.c.count>1)\
                            .filter((totalsSQ.c.count/totalsSQ.c.total_count)>Config.MIN_CLASSIFICATION_RATIO[dataType])\
                            .subquery()
        labelstableSQ = db.session.query(labelstable.c.cluster_id.label('cluster_id'),Translation.classification.label('classification'))\
                                .join(Translation,Translation.label_id==labelstable.c.label_id)\
                                .join(Cluster,Cluster.id==labelstable.c.cluster_id)\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Translation.task_id==task_id)\
                                .subquery()
        sq = sq.join(classificationSQ,classificationSQ.c.cluster_id==Cluster.id)\
                                .outerjoin(labelstableSQ,and_(labelstableSQ.c.cluster_id==Cluster.id,labelstableSQ.c.classification==classificationSQ.c.classification))\
                                .filter(labelstableSQ.c.classification==None)\
                                .filter(~Cluster.labels.any(Label.id==GLOBALS.knocked_id))
        
    # elif (taggingLevel == '-6'):
    #     # NOTE: This is not currently used (is for check masked sightings)
    #     # Masked sightings
    #     sq = sq.join(Labelgroup).filter(Labelgroup.task_id==task_id).filter(Labelgroup.checked==False)

    elif (taggingLevel == '-7'):
        # Empty clusters
        cluster_sq = db.session.query(Cluster.id)\
                            .join(Image, Cluster.images)\
                            .join(Detection)\
                            .filter(Cluster.task_id==task_id)\
                            .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                            .distinct().subquery()  

        sq = sq.outerjoin(cluster_sq,Cluster.id==cluster_sq.c.id).filter(cluster_sq.c.id==None).join(Labelgroup).filter(Labelgroup.task_id==task_id).filter(Labelgroup.checked==False)

    elif (taggingLevel == '-8'):
        # Related cluster check
        clusterTimestampsSQ = db.session.query(\
                                Cluster.id.label('cluster_id'),\
                                func.min(Image.corrected_timestamp).label('start_time'),\
                                func.max(Image.corrected_timestamp).label('end_time'),\
                                Camera.trapgroup_id.label('trapgroup_id')\
                            )\
                            .join(Image,Cluster.images)\
                            .join(Camera)\
                            .filter(Cluster.task_id==task_id)\
                            .group_by(Cluster.id)\
                            .subquery()

        Cluster1 = alias(Cluster)
        Cluster2 = alias(Cluster)
        ClusterTimestampsSQ1 = alias(clusterTimestampsSQ)
        ClusterTimestampsSQ2 = alias(clusterTimestampsSQ)
        Labelstable2 = alias(labelstable)

        Labelstable1 = db.session.query(labelstable.c.cluster_id.label('cluster_id'),labelstable.c.label_id.label('label_id'),Label.parent_id.label('parent_id'))\
                    .join(Label,labelstable.c.label_id==Label.id)\
                    .subquery()

        relatedClustersSQ = db.session.query(Cluster1.c.id.label('cluster_id'))\
                                    .join(Task,Cluster1.c.task_id==Task.id)\
                                    .join(Cluster2,Cluster2.c.task_id==Task.id)\
                                    .join(ClusterTimestampsSQ1,ClusterTimestampsSQ1.c.cluster_id==Cluster1.c.id)\
                                    .join(ClusterTimestampsSQ2,ClusterTimestampsSQ2.c.cluster_id==Cluster2.c.id)\
                                    .join(Labelstable2,Labelstable2.c.cluster_id==Cluster2.c.id)\
                                    .outerjoin(Labelstable1,\
                                        (Labelstable1.c.cluster_id == Cluster1.c.id) & \
                                        ((Labelstable2.c.label_id == Labelstable1.c.label_id) | (Labelstable2.c.label_id==Labelstable1.c.parent_id)))\
                                    .filter(Task.id==task_id)\
                                    .filter(Cluster1.c.id!=Cluster2.c.id)\
                                    .filter(ClusterTimestampsSQ1.c.trapgroup_id==ClusterTimestampsSQ2.c.trapgroup_id)\
                                    .filter(or_(\
                                        func.abs(func.timestampdiff(literal_column("SECOND"), ClusterTimestampsSQ1.c.end_time, ClusterTimestampsSQ2.c.start_time)) < Config.RELATED_CLUSTER_TIME,\
                                        func.abs(func.timestampdiff(literal_column("SECOND"), ClusterTimestampsSQ1.c.start_time, ClusterTimestampsSQ2.c.end_time)) < Config.RELATED_CLUSTER_TIME\
                                    ))\
                                    .filter(Labelstable1.c.label_id.is_(None))\
                                    .filter(~Labelstable2.c.label_id.in_([GLOBALS.nothing_id,GLOBALS.unknown_id,GLOBALS.knocked_id]))\
                                    .group_by(Cluster1.c.id,Cluster2.c.id)\
                                    .subquery()

        sq = sq.join(relatedClustersSQ,relatedClustersSQ.c.cluster_id==Cluster.id)

    else:
        # Specific label levels
        if ',' in taggingLevel:
            tL = re.split(',',taggingLevel)
            species = tL[1]
            if species.isdigit():
                label = db.session.query(Label).get(species)
            else:
                if species=='Vehicles/Humans/Livestock':
                    label=db.session.query(Label).get(GLOBALS.vhl_id)
                else:
                    label = db.session.query(Label).filter(Label.task_id==task_id).filter(Label.description==species).first()
            task = db.session.query(Task).get(task_id)
            
            if tL[0] == '-4':
                # Cluster-level individual ID
                # sq = sq.filter(Cluster.examined==False)

                individualsSQ = db.session.query(Individual)\
                                    .filter(Individual.species==label.description)\
                                    .filter(Individual.tasks.contains(task))\
                                    .subquery()

                sq = sq.join(Labelgroup)\
                        .outerjoin(individualsSQ,Detection.individuals)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Labelgroup.labels.contains(label))\
                        .filter(individualsSQ.c.id==None)

            elif tL[0] == '-2':
                # Species-level informational tagging
                sq = sq.join(Labelgroup)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Labelgroup.labels.contains(label))\
                        .filter(Cluster.skipped==False)

            elif tL[0] == '-9':
                # Pose review: a detection of this label that the height job has
                # already touched and that has not been checked.
                touched = or_(
                    Detection.pose_keypoints.any(),
                    Detection.shoulder_height != None,
                    Detection.back_length != None,
                    Detection.tail_height != None,
                )
                sq = sq.join(Labelgroup)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Labelgroup.labels.contains(label))\
                        .filter(Detection.pose_checked==False)\
                        .filter(touched)

        # Species-level labelling
        else:
            label = db.session.query(Label).get(int(taggingLevel))
            if isBounding:
                sq = sq.join(Labelgroup).filter(Labelgroup.task_id==task_id).filter(Labelgroup.labels.contains(label)).filter(Labelgroup.checked==False)
            else:
                sq = sq.join(Labelgroup)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Labelgroup.labels.contains(label))\
                        .filter(Cluster.skipped==False)

    return sq

def chunker(seq, size):
    '''Breaks down the specified sequence into batches of the specified size.'''
    return (seq[pos:pos + size] for pos in range(0, len(seq), size))

def md5(fname):
    '''Generates the md5 hash for a file'''
    hash_md5 = hashlib.md5()
    with open(fname, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            hash_md5.update(chunk)
    return hash_md5.hexdigest()

@celery.task(bind=True,max_retries=5)
def batch_crops(self,image_ids,source,min_area,destBucket,external,update_image_info):
    '''Batch cropping job to parallelise the process on worker instances.'''

    try:
        pool = Pool(processes=4)
        for image_id in image_ids:
            pool.apply_async(save_crops,(int(image_id),source,min_area,destBucket,external,update_image_info))
        pool.close()
        pool.join()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))
    
    finally:
        db.session.remove()

    return True

# @celery.task(bind=True,max_retries=5)
# def extract_labels(self,image_ids,source,external,label_source,task_id):
#     try:
#         for image_id in image_ids:
#             image = db.session.query(Image).get(image_id)

#             # Download file
#             print('Downloading file...')
#             with tempfile.NamedTemporaryFile(delete=True, suffix='.JPG') as temp_file:
#                 if external:
#                     attempts = 0
#                     retry = True
#                     while retry and (attempts < 10):
#                         attempts += 1
#                         try:
#                             response = requests.get(source+'/'+image.camera.path+'/'+image.filename, timeout=30)
#                             assert (response.status_code==200) and ('image' in response.headers['content-type'].lower())
#                             retry = False
#                         except:
#                             retry = True
#                     with open(temp_file.name, 'wb') as handler:
#                         handler.write(response.content)
#                 else:
#                     GLOBALS.s3client.download_file(Bucket=source, Key=image.camera.path+'/'+image.filename, Filename=temp_file.name)
#                 print('Success')

#                 # Extract exif labels
#                 print('Extracting Labels')
#                 try:
#                     cluster = Cluster(task_id=task_id)
#                     db.session.add(cluster)
#                     cluster.images = [image]
#                     print('Cluster created')
#                     if label_source=='iptc':
#                         print('type: iptc')
#                         info = IPTCInfo(temp_file.name)
#                         print('Info extracted')
#                         for label_name in info['keywords']:
#                             description = label_name.decode()
#                             print('Handling label: {}'.format(description))
#                             label = db.session.query(Label).filter(Label.description==description).filter(Label.task_id==task_id).first()
#                             if not label:
#                                 print('Creating label')
#                                 label = Label(description=description,task_id=task_id)
#                                 db.session.add(label)
#                                 db.session.commit()
#                             cluster.labels.append(label)
#                             print('label added')
#                     db.session.commit()
#                     print('Success')
#                 except:
#                     print("Skipping {} could not extract labels...".format(image.camera.path+'/'+image.filename))

#     except Exception as exc:
#         app.logger.info(' ')
#         app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
#         app.logger.info(traceback.format_exc())
#         app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
#         app.logger.info(' ')
#         self.retry(exc=exc, countdown= retryTime(self.request.retries))
    
#     finally:
#         db.session.remove()

#     return True

def save_crops(image_id,source,min_area,destBucket,external,update_image_info,label_source=None,task_id=None,check=False):
    '''
    Crops all the detections out of the supplied image and saves them to S3 for training purposes.

        Parameters:
            image_id (int): The image being processed
            source (str): The image source - S3 bucket, or root URL if external
            min_area (float): The minimum area of a detection gor it to be cropped
            destBucket (str): The bucket where the crops must be saved
            external (bool): Whether the image is stored outside of S3
            update_image_info (bool): Whether to update the image hash and timestamp in the database
            label_source (str): If not None, the exif field to extract image labels from (for pipelining data)
            task_id (int): The task to which the exif labels must be added
    '''

    image = db.session.query(Image).get(image_id)

    try:
        if Config.DEBUGGING: print('Asserting image')
        assert image
        if Config.DEBUGGING: print('Success')

        if check:
            detection = rDets(db.session.query(Detection).filter(Detection.image_id==image_id)).first()
            key = image.camera.path+'/'+image.filename[:-4] + '_' + str(detection.id) + '.jpg'
            try:
                check = GLOBALS.s3client.head_object(Bucket=destBucket,Key=key)
                # it already exists: bail out
                return False
            except:
                pass

        # Download file
        print('Downloading file...')
        with tempfile.NamedTemporaryFile(delete=True, suffix='.JPG') as temp_file:
            if external:
                attempts = 0
                retry = True
                while retry and (attempts < 10):
                    attempts += 1
                    try:
                        response = requests.get(source+'/'+image.camera.path+'/'+image.filename, timeout=30)
                        assert (response.status_code==200) and ('image' in response.headers['content-type'].lower())
                        retry = False
                    except:
                        retry = True
                with open(temp_file.name, 'wb') as handler:
                    handler.write(response.content)
            else:
                if source:
                    GLOBALS.s3client.download_file(Bucket=source, Key=image.camera.path+'/'+image.filename, Filename=temp_file.name)
                else:
                    GLOBALS.s3client.download_file(Bucket=Config.BUCKET, Key=image.camera.path+'/'+image.filename, Filename=temp_file.name)
            if Config.DEBUGGING:print('Success')

            if Config.DEBUGGING: print('Opening image...')
            with pilImage.open(temp_file.name) as img:
                img.load()

            assert img
            if Config.DEBUGGING: print('Success')
                
            # always save as RGB for consistency
            if img.mode != 'RGB':
                if Config.DEBUGGING: print('Converting to RGB')
                img = img.convert(mode='RGB')

            if update_image_info:
                # Get image hash
                if Config.DEBUGGING: print('Updating image hash...')
                try:
                    image.etag = md5(temp_file.name)
                    image.hash = generate_raw_image_hash(temp_file.name)
                    db.session.commit()
                    if Config.DEBUGGING: print('Success')
                except:
                    print("Skipping {} could not generate hash...".format(image.camera.path+'/'+image.filename))

                # Attempt to extract and save timestamp
                if Config.DEBUGGING: print('Updating timestamp...')
                try:
                    t = pyexifinfo.get_json(temp_file.name)[0]
                    timestamp = None
                    for field in ['EXIF:DateTimeOriginal','MakerNotes:DateTimeOriginal']:
                        if field in t.keys():
                            timestamp = datetime.strptime(t[field], '%Y:%m:%d %H:%M:%S')
                            break
                    assert timestamp
                    image.timestamp = timestamp
                    db.session.commit()
                    if Config.DEBUGGING: print('Success')
                except:
                    if Config.DEBUGGING: print("Skipping {} could not extract EXIF timestamp...".format(image.camera.path+'/'+image.filename))

                # Extract exif labels
                if Config.DEBUGGING: print('Extracting Labels')
                if label_source:
                    try:
                        cluster = Cluster(task_id=task_id)
                        db.session.add(cluster)
                        cluster.images = [image]
                        if Config.DEBUGGING: print('Cluster created')
                        if label_source=='iptc':
                            print('type: iptc')
                            info = IPTCInfo(temp_file.name)
                            if Config.DEBUGGING: print('Info extracted')
                            labelgroups = []
                            for detection in image.detections:
                                labelgroup = Labelgroup(task_id=task_id,detection=detection)
                                db.session.add(labelgroup)
                                labelgroups.append(labelgroup)
                            for label_name in info['keywords']:
                                description = label_name.decode()
                                if Config.DEBUGGING: print('Handling label: {}'.format(description))
                                label = db.session.query(Label).filter(Label.description==description).filter(Label.task_id==task_id).first()
                                if not label:
                                    if Config.DEBUGGING: print('Creating label')
                                    label = Label(description=description,task_id=task_id)
                                    db.session.add(label)
                                    db.session.commit()
                                cluster.labels.append(label)
                                for labelgroup in labelgroups:
                                    labelgroup.labels.append(label)
                                if Config.DEBUGGING: print('label added')
                        elif label_source=='path':
                            descriptions = [image.camera.path.split('/')[-1],image.camera.path.split('/')[-1]]
                            for description in descriptions:
                                if Config.DEBUGGING: print('Handling label: {}'.format(description))
                                label = db.session.query(Label).filter(Label.description==description).filter(Label.task_id==task_id).first()
                                if not label:
                                    if Config.DEBUGGING: print('Creating label')
                                    label = Label(description=description,task_id=task_id)
                                    db.session.add(label)
                                    db.session.commit()
                                cluster.labels.append(label)
                                if Config.DEBUGGING: print('label added')
                        db.session.commit()
                        if Config.DEBUGGING: print('Success')
                    except:
                        if Config.DEBUGGING: print("Skipping {} could not extract labels...".format(image.camera.path+'/'+image.filename))

            # crop the detections if they have sufficient area and score
            if Config.DEBUGGING: print('Cropping detections...')
            for detection in image.detections:
                area = (detection.right-detection.left)*(detection.bottom-detection.top)
                
                if (area > min_area) and (detection.score>Config.DETECTOR_THRESHOLDS[detection.source]):
                    key = image.camera.path+'/'+image.filename[:-4] + '_' + str(detection.id) + '.jpg'
                    bbox = [detection.left,detection.top,(detection.right-detection.left),(detection.bottom-detection.top)]
                    if Config.DEBUGGING: print('Crropping detection {} on image {}'.format(bbox,key))
                    save_crop(img, bbox_norm=bbox, square_crop=True, bucket=destBucket, key=key)
                    if Config.DEBUGGING: print('Success')
        print('Finished processing image!')
    
    except:
        print('Error processing image {}'.format(image.camera.path+'/'+image.filename))
        if update_image_info and image:
            print('Trying to delete image from database...')
            try:
                # delete if corrupt or inaccessible
                for detection in image.detections:
                    for point in list(detection.pose_keypoints):
                        db.session.delete(point)
                    for embedding in list(detection.embeddings):
                        db.session.delete(embedding)
                    for feature in list(detection.features):
                        db.session.delete(feature)
                    db.session.delete(detection)
                db.session.delete(image)
                db.session.commit()
                print('Success')
            except:
                print('Failed to delete image {}'.format(image_id))
    
    finally:
        db.session.remove()

    return True

def save_crop(img, bbox_norm, square_crop, bucket, key):
    """
    Crops an image and saves the crop to the specified S3 bucket.

        Parameters:
            img (PIL.Image): the image to crop
            bbox_norm (list): The normalised bounding box to be be cropped [xmin, ymin, width, height]
            square_crop (bool): Whether to crop bounding boxes as a square
            bucket (str): The S3 bucket where the crops must be saved
            key (str): The key where the crop should be saved

        Returns:
            True if a crop was saved, False otherwise
    """
    img_w, img_h = img.size
    xmin = int(bbox_norm[0] * img_w)
    ymin = int(bbox_norm[1] * img_h)
    box_w = int(bbox_norm[2] * img_w)
    box_h = int(bbox_norm[3] * img_h)

    if square_crop:
        # expand box width or height to be square, but limit to img size
        box_size = max(box_w, box_h)
        xmin = max(0, min(
            xmin - int((box_size - box_w) / 2),
            img_w - box_w))
        ymin = max(0, min(
            ymin - int((box_size - box_h) / 2),
            img_h - box_h))
        box_w = min(img_w, box_size)
        box_h = min(img_h, box_size)

    if box_w == 0 or box_h == 0:
        return False

    # Image.crop() takes box=[left, upper, right, lower]
    crop = img.crop(box=[xmin, ymin, xmin + box_w, ymin + box_h])

    if square_crop and (box_w != box_h):
        # pad to square using 0s
        crop = ImageOps.pad(crop, size=(box_size, box_size), color=0)

    try:
        with tempfile.NamedTemporaryFile(delete=True, suffix='.jpg') as temp_file:
            crop.save(temp_file.name)
            GLOBALS.s3client.put_object(Bucket=bucket,Key=key,Body=temp_file)
    except:
        print('Error saving crop: {}'.format(key))

    return True

def list_all(bucket,prefix,include_size=False,include_restored=False,include_all=False):
    """list_all is just a thin wrapper around list_objects_v2 to remove the limitation that only the first 1000 objects
    are returned. list_all will call list_objects_v2 as many times as required in order to return all the results."""

    prefixes=[]
    contents=[]
    resp = GLOBALS.s3client.list_objects_v2(Bucket=bucket, Delimiter='/',Prefix=prefix, OptionalObjectAttributes=['RestoreStatus'])
    lp=len(prefix)
    while True:
        if 'CommonPrefixes' in resp.keys():
            prefixes+=[p['Prefix'][lp:-1] for p in resp['CommonPrefixes']]
        if 'Contents' in resp.keys():
            # contents += [f['Key'].split('/')[-1] for f in resp['Contents']]
            for f in resp['Contents']:
                if include_all:
                    if include_size:
                        contents.append((f['Key'].split('/')[-1],f['Size']))
                    else:
                        contents.append(f['Key'].split('/')[-1])
                else:
                    if 'STANDARD' in f['StorageClass'] or 'INTELLIGENT_TIERING' in f['StorageClass']:
                        if include_size:
                            contents.append((f['Key'].split('/')[-1],f['Size']))
                        else:
                            contents.append(f['Key'].split('/')[-1])
                    else:
                        if include_restored:
                            if 'RestoreStatus' in f.keys() and 'RestoreExpiryDate' in f['RestoreStatus'].keys():
                                if include_size:
                                    contents.append((f['Key'].split('/')[-1],f['Size']))
                                else:
                                    contents.append(f['Key'].split('/')[-1])
        if resp['IsTruncated']:
            resp = GLOBALS.s3client.list_objects_v2(Bucket=bucket, Delimiter='/',Prefix=prefix, ContinuationToken=resp['NextContinuationToken'], OptionalObjectAttributes=['RestoreStatus'])
        else:
            return prefixes,contents

def scaleDbCapacity(required_capacity):
    '''Scales the Aurora db capacity to the specified level. Returns the current capacity.'''

    if required_capacity>=1:
        required_capacity = 2**math.ceil(math.log(required_capacity,2))
    else:
        required_capacity=1
    if required_capacity>Config.MAX_AURORA: required_capacity=Config.MAX_AURORA
    if required_capacity<Config.MIN_AURORA: required_capacity=Config.MIN_AURORA

    # Find current capacity
    client = boto3.client('rds',region_name=Config.AWS_REGION)
    response = client.describe_db_clusters(
        DBClusterIdentifier=Config.DB_CLUSTER_NAME
    )
    if ('DBClusters' in response) and (len(response['DBClusters']) > 0):
        current_capacity = response['DBClusters'][0]['Capacity']

        # Get time since last request
        last_aurora_request = GLOBALS.redisClient.get('last_aurora_request')
        if not last_aurora_request:
            last_aurora_request = 0
        else:
            last_aurora_request = int(last_aurora_request.decode())
        time_since_last_request = round((datetime.utcnow()-datetime(1970, 1, 1)).total_seconds()) - last_aurora_request

        # Scale DB capacity if needed
        if (current_capacity < required_capacity) and (time_since_last_request > 300):
            try:
                client.modify_current_db_cluster_capacity(
                    DBClusterIdentifier=Config.DB_CLUSTER_NAME,
                    Capacity=required_capacity,
                    SecondsBeforeTimeout=300,
                    TimeoutAction='RollbackCapacityChange'
                )

                # Record the request time
                GLOBALS.redisClient.set('last_aurora_request',round((datetime.utcnow()-datetime(1970, 1, 1)).total_seconds()))

                # Increment the request count
                aurora_request_count = GLOBALS.redisClient.get('aurora_request_count')
                if not aurora_request_count:
                    aurora_request_count = 0
                else:
                    aurora_request_count = int(aurora_request_count.decode())
                aurora_request_count += 1
                GLOBALS.redisClient.set('aurora_request_count',aurora_request_count)

            except:
                pass
            
        return current_capacity
    
    else:
        return 'error'

def all_equal(iterator):
    '''Efficient methos for checking if all items in an iterator are equal.'''
    iterator = iter(iterator)
    try:
        first = next(iterator)
    except StopIteration:
        return True
    return all(first == x for x in iterator)

def re_evaluate_trapgroup_examined(trapgroup_id,task_id):
    '''Re-evaluates the examined status of a trapgroup's clusters.'''

    task = db.session.query(Task).get(task_id)

    clusters = db.session.query(Cluster)\
                        .join(Image,Cluster.images)\
                        .join(Camera)\
                        .filter(Camera.trapgroup_id==trapgroup_id)\
                        .filter(Cluster.task_id==task_id)\
                        .filter(Cluster.examined==False)\
                        .distinct().all()

    for cluster in clusters:
        cluster.examined = True

    sq = db.session.query(Cluster) \
                .join(Image, Cluster.images) \
                .join(Detection)\
                .join(Camera)\
                .filter(Camera.trapgroup_id==trapgroup_id)

    sq = taggingLevelSQ(sq,task.tagging_level,task.is_bounding,task_id,trapgroup_id)

    clusters = sq.filter(Cluster.task_id == task_id) \
                    .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                    .filter(Detection.static == False) \
                    .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                    .distinct().all()

    # for chunk in chunker(clusters,2500):
    for cluster in clusters:
        cluster.examined = False
        cluster.required_images = []
    db.session.commit()

    if not (any(item in task.tagging_level for item in ['-4','-5','-7']) or task.is_bounding):
        prep_required_images(task_id,trapgroup_id)
        db.session.commit()

    return True

def getClusterClassifications(cluster_id):
    '''Returns an ordered list of classifications for a given cluster along with their respective ratio of detections.'''
    
    startTime=time.time()
    cluster = db.session.query(Cluster).get(cluster_id)
    task = cluster.task
    classifier_id = db.session.query(Classifier.id).join(Survey).join(Task).filter(Task.id==cluster.task_id).first()[0]
    dataType = db.session.query(Survey.type).join(Task).filter(Task.id==cluster.task_id).first()[0]
    
    classSQ = db.session.query(Label.id.label('label_id'),func.count(distinct(Detection.id)).label('count'))\
                            .join(Translation)\
                            .join(Detection,Detection.classification==Translation.classification)\
                            .join(Image)\
                            .join(ClassificationLabel,ClassificationLabel.classification==Detection.classification) \
                            .filter(ClassificationLabel.classifier_id==classifier_id) \
                            .filter(Detection.class_score>ClassificationLabel.threshold) \
                            .filter(Translation.task==task)\
                            .filter(Image.clusters.contains(cluster))\
                            .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                            .filter(Detection.static == False) \
                            .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                            .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType])\
                            .group_by(Label.id)\
                            .subquery()
    
    # classSQ = db.session.query(Label.id.label('label_id'),func.count(distinct(Detection.id)).label('count'))\
    #                         .join(Translation)\
    #                         .join(Detection,Detection.classification==Translation.classification)\
    #                         .join(Image)\
    #                         .join(Camera)\
    #                         .join(Trapgroup)\
    #                         .join(Survey)\
    #                         .join(Classifier)\
    #                         .filter(Translation.task==task)\
    #                         .filter(Image.clusters.contains(cluster))\
    #                         .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
    #                         .filter(Detection.static == False) \
    #                         .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
    #                         .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.DET_AREA)\
    #                         .filter(Detection.class_score>Classifier.threshold) \
    #                         .group_by(Label.id)\
    #                         .subquery()
    
    clusterDetCount = db.session.query(Detection)\
                            .join(Image)\
                            .filter(Image.clusters.contains(cluster))\
                            .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                            .filter(Detection.static == False) \
                            .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                            .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType])\
                            .distinct().count()

    possibilities = [r[0] for r in db.session.query(Label.id)\
                            .join(classSQ,classSQ.c.label_id==Label.id)\
                            .filter(classSQ.c.count/clusterDetCount>=Config.MIN_CLASSIFICATION_RATIO[dataType])\
                            .filter(classSQ.c.count>1)\
                            .distinct().all()]
    
    classifications = db.session.query(Label.description,classSQ.c.count/clusterDetCount)\
                            .join(classSQ,classSQ.c.label_id==Label.id)\
                            .filter(classSQ.c.count/clusterDetCount>=Config.MIN_CLASSIFICATION_RATIO[dataType])\
                            .filter(classSQ.c.count>1)\
                            .filter(or_(~Label.parent_id.in_(possibilities),Label.parent_id==None))\
                            .filter(~Label.clusters.contains(cluster))\
                            .order_by(classSQ.c.count.desc())\
                            .distinct().all()
    
    classifications = [[item[0],float(item[1])] for item in classifications]
    
    if Config.DEBUGGING: print('Cluster classifications fetched in {}'.format(time.time()-startTime))
    
    return classifications

def getRelatedClusterLabels(cluster_id):
    '''Returns all the labels from related clusters that are not associated with the current cluster.'''

    cluster = db.session.query(Cluster).get(cluster_id)

    clusterTimestampsSQ = db.session.query(\
                                        Cluster.id.label('cluster_id'),\
                                        func.min(Image.corrected_timestamp).label('start_time'),\
                                        func.max(Image.corrected_timestamp).label('end_time'),\
                                        Camera.trapgroup_id.label('trapgroup_id')\
                                    )\
                                    .join(Image,Cluster.images)\
                                    .join(Camera)\
                                    .filter(Cluster.task_id==cluster.task_id)\
                                    .group_by(Cluster.id)\
                                    .subquery()

    Cluster1 = alias(Cluster)
    Cluster2 = alias(Cluster)
    ClusterTimestampsSQ1 = alias(clusterTimestampsSQ)
    ClusterTimestampsSQ2 = alias(clusterTimestampsSQ)
    Labelstable2 = alias(labelstable)
    Label2 = alias(Label)

    Labelstable1 = db.session.query(labelstable.c.cluster_id.label('cluster_id'),labelstable.c.label_id.label('label_id'),Label.parent_id.label('parent_id'))\
                    .join(Label,labelstable.c.label_id==Label.id)\
                    .subquery()

    labels = db.session.query(Cluster1.c.id,func.group_concat(Label2.c.description))\
                                .join(Task,Cluster1.c.task_id==Task.id)\
                                .join(Cluster2,Cluster2.c.task_id==Task.id)\
                                .join(ClusterTimestampsSQ1,ClusterTimestampsSQ1.c.cluster_id==Cluster1.c.id)\
                                .join(ClusterTimestampsSQ2,ClusterTimestampsSQ2.c.cluster_id==Cluster2.c.id)\
                                .join(Labelstable2,Labelstable2.c.cluster_id==Cluster2.c.id)\
                                .join(Label2,Label2.c.id==Labelstable2.c.label_id)\
                                .outerjoin(Labelstable1,\
                                    (Labelstable1.c.cluster_id == Cluster1.c.id) & \
                                    ((Labelstable2.c.label_id == Labelstable1.c.label_id) | (Labelstable2.c.label_id==Labelstable1.c.parent_id)))\
                                .filter(Task.id==cluster.task_id)\
                                .filter(Cluster1.c.id!=Cluster2.c.id)\
                                .filter(ClusterTimestampsSQ1.c.trapgroup_id==ClusterTimestampsSQ2.c.trapgroup_id)\
                                .filter(or_(\
                                    func.abs(func.timestampdiff(literal_column("SECOND"), ClusterTimestampsSQ1.c.end_time, ClusterTimestampsSQ2.c.start_time)) < Config.RELATED_CLUSTER_TIME,\
                                    func.abs(func.timestampdiff(literal_column("SECOND"), ClusterTimestampsSQ1.c.start_time, ClusterTimestampsSQ2.c.end_time)) < Config.RELATED_CLUSTER_TIME\
                                ))\
                                .filter(Labelstable1.c.label_id.is_(None))\
                                .filter(~Labelstable2.c.label_id.in_([GLOBALS.nothing_id,GLOBALS.unknown_id,GLOBALS.knocked_id]))\
                                .filter(Cluster1.c.id==cluster_id)\
                                .group_by(Cluster1.c.id,Cluster2.c.id)\
                                .distinct().all()

    result = []
    for row in labels:
        if row[1]:
            result.extend([[label,1] for label in row[1].split(',') if [label,1] not in result])

    return result

def checkFile(file,folder):
    '''Checks if a file exists in S3. Returns the filename if it does and None otherwise.'''
    try:
        if Config.DEBUGGING: print('checking {}'.format(folder + '/' + file))
        check = GLOBALS.s3client.head_object(Bucket=Config.BUCKET,Key=folder + '/' + file)
        return file
    except:
        if Config.DEBUGGING: print('{} does not exist'.format(folder + '/' + file))
        # file does not exist
        return None

def checkFileExist(file,folder):
    '''Checks if a file exists in db & s3. Returns the filename if it does and None otherwise.'''
    try:
        filename = file['name']
        hash = file['hash']
        common_path = folder + '/' + filename.split('/')[0] + '/%' 
        common_path = common_path.replace('_','\\_')

        if Config.DEBUGGING: app.logger.info('checking {} with hash {}'.format(folder + '/' + filename,hash))

        if hash == '' or hash == None or len(hash) < 32:
            if Config.DEBUGGING: app.logger.info('{} does not have a hash'.format(folder + '/' + filename))
            return filename, False

        if re.compile('(\.jpe?g$)|(_jpe?g$)', re.I).search(filename):
            check = db.session.query(Image).join(Camera).filter(Image.hash==hash).filter(Camera.path.like(common_path)).first()
        elif re.compile('(\.avi$)|(\.mp4$)|(\.mov$)', re.I).search(filename):
            check = db.session.query(Video).join(Camera).filter(Video.hash==hash).filter(Camera.path.like(common_path)).first()

        if check:
            if Config.DEBUGGING: app.logger.info('{} exists in db'.format(folder + '/' + filename))
            return filename, False
        else:
            try: 
                s3_check = GLOBALS.s3client.head_object(Bucket=Config.BUCKET,Key=folder + '/' + filename)
                if Config.DEBUGGING: app.logger.info('{} exists in S3'.format(folder + '/' + filename))
                return filename, True
            except:
                if Config.DEBUGGING: app.logger.info('{} does not exist'.format(folder + '/' + filename))
                return None, False
    except:
        if Config.DEBUGGING: app.logger.info('{} does not exist'.format(folder + '/' + filename))
        # file does not exist
        return None, False

def checkFilesExist(files,folder,survey_id):
    '''Checks if a list of files exists in db & s3. Returns the filename if it does and None otherwise.'''

    starttime = time.time()
    already_uploaded = []  
    not_imported = []
    req_lambda = []
    new_names = {}

    hash_dict = {}
    camera_paths = []
    
    for file in files:
        hash_dict[folder + '/' +file['name']] = file['hash']

    survey_path = folder + '/' + files[0]['name'].split('/')[0] + '/%'
    survey_path = survey_path.replace('_','\\_')

    calibration_code = Config.CALIBRATION_FOLDER_KEYWORD
    # Previous: read survey.calibration_code and skip if None.
    # if survey_id:
    #     calibration_code = db.session.query(Survey.calibration_code).filter(Survey.id == survey_id).scalar()
    #     if not calibration_code or calibration_code == 'None':
    #         calibration_code = None

    cal_duplicates = set()
    if calibration_code and survey_id:
        from app.functions.imports import (
            calibration_comp_dest_key,
            calibration_destination_taken,
            parse_calibration_distance_filename,
        )
        for file_path in hash_dict:
            dest_key = calibration_comp_dest_key(file_path, calibration_code)
            if not dest_key:
                continue
            distance = parse_calibration_distance_filename(file_path.rsplit('/', 1)[-1])
            if dest_key and calibration_destination_taken(dest_key, survey_id, distance=distance):
                cal_duplicates.add(file_path)

    # Check if the files are already in the database based on the hash
    hashes = list(hash_dict.values())
    hash_check = db.session.query(Image.hash).join(Camera).filter(Image.hash.in_(hashes)).filter(Camera.path.like(survey_path))
    vid_hash_check = db.session.query(Video.hash).join(Camera).filter(Video.hash.in_(hashes)).filter(Camera.path.like(survey_path))
    hash_check = [h[0] for h in hash_check.union(vid_hash_check).distinct().all()]

    remaining_hashes = set(hashes) - set(hash_check)
    if remaining_hashes:
        hash_check2 = db.session.query(Image.hash).join(Camera).join(Trapgroup).filter(Trapgroup.survey_id==survey_id).filter(Image.hash.in_(remaining_hashes))
        vid_hash_check2 = db.session.query(Video.hash).join(Camera).join(Trapgroup).filter(Trapgroup.survey_id==survey_id).filter(Video.hash.in_(remaining_hashes))
        hash_check2 = [h[0] for h in hash_check2.union(vid_hash_check2).distinct().all()]
        hash_check = list(set(hash_check + hash_check2))

    for file in hash_dict:
        if file in cal_duplicates:
            already_uploaded.append(file)
        elif hash_dict[file] in hash_check:
            already_uploaded.append(file)
        else:
            not_imported.append(file)

    if not_imported:
        camera_paths = [file.rsplit('/',1)[0] for file in not_imported]
        common_camera_path = os.path.commonpath(camera_paths)
        common_camera_path = common_camera_path.replace('_','\\_')

        # Get files in db with the same path but different hash
        files_in_db = db.session.query(Image.filename,Camera.path, Image.hash)\
                                .join(Camera)\
                                .filter(Camera.path.in_(camera_paths))\
                                .filter(Image.hash.notin_(hashes))\
                                .filter(~Camera.videos.any())
        
        videos_in_db = db.session.query(Video.filename,Camera.path, Video.hash)\
                                .join(Camera)\
                                .filter(Camera.path.like(common_camera_path + '/%'))\
                                .filter(Video.hash.notin_(hashes))\
        
        files_in_db = {r[1].split('/_video_images_/')[0] + '/' + r[0]: r[2] for r in files_in_db.union(videos_in_db).distinct().all()}

        # Check if the files are in S3 and if they are, check if they have the same hash as the file in S3 otherwise generate a new name                   
        for file in not_imported:
            req_new_name = False
            try:
                filename = file.rsplit('/',1)[1]
                if len(filename) > 64:
                    filename = hash_dict[file] + '.' + filename.rsplit('.',1)[1]  # If filename is too long, replace it with the hash
                    new_names[file.split('/', 1)[1]] = filename
                    continue

                file_db = files_in_db.get(file)
                if file_db:
                    if file_db != hash_dict[file]:
                        req_new_name = True
                    else:
                        already_uploaded.append(file)
                else:
                    s3_hash = generate_hash_from_s3(Config.BUCKET,file)
                    if s3_hash:
                        if s3_hash == hash_dict[file]:
                            already_uploaded.append(file)
                            req_lambda.append(file.split('/',1)[1])
                        else:
                            req_new_name = True
                if req_new_name:
                    counter = 1 
                    filename, ext = file.rsplit('.',1)
                    new_name = filename + '_(' + str(counter) + ').' + ext
                    while files_in_db.get(new_name):
                        counter += 1
                        new_name =  filename + '_(' + str(counter) + ').' + ext
                    s3_nn_hash = generate_hash_from_s3(Config.BUCKET,new_name)
                    if s3_nn_hash:
                        if s3_nn_hash == hash_dict[file]:
                            already_uploaded.append(file)
                            req_lambda.append(file.split('/',1)[1])
                            if len(new_name.rsplit('/',1)[1]) > 64:
                                new_name = hash_dict[file] + '.' + ext
                            else:
                                new_names[file.split('/', 1)[1]] = new_name.rsplit('/',1)[1]
                        else:
                            counter += 1
                            new_name = filename + '_(' + str(counter) + ').' + ext
                            if len(new_name.rsplit('/',1)[1]) > 64:
                                new_name = hash_dict[file] + '.' + ext
                            else:
                                new_names[file.split('/', 1)[1]] = new_name.rsplit('/',1)[1]
                    else:
                        if len(new_name.rsplit('/',1)[1]) > 64:
                            new_name = hash_dict[file] + '.' + ext
                        else:
                            new_names[file.split('/', 1)[1]] = new_name.rsplit('/',1)[1]
            except:
                pass

    # Remove the folder name by splitting the first part of the path
    already_uploaded = [x.split('/', 1)[1] for x in already_uploaded]

    if Config.DEBUGGING: 
        app.logger.info('Checked files in {} seconds'.format(time.time()-starttime))
        app.logger.info('Already uploaded: {}, Req Lambda: {}, New names: {}'.format(len(already_uploaded),len(req_lambda),len(new_names)))

    return already_uploaded, req_lambda, new_names

def generate_hash_from_s3(bucket,key):
    '''Generates a hash of an image stored in S3.'''
    try:
        response = GLOBALS.s3client.get_object(Bucket=bucket,Key=key)
        if re.compile('(\.avi$)|(\.mp4$)|(\.mov$)', re.I).search(key):
            hash = hashlib.md5(response['Body'].read()).hexdigest()
        else:
            output=io.BytesIO()
            piexif.insert(piexif.dump({'0th': {}, '1st': {}, 'Exif': {}, 'GPS': {}, 'Interop': {}, 'thumbnail': None}),response['Body'].read(),output)
            hash = hashlib.md5(output.getbuffer()).hexdigest()
        return hash
    except:
        return None

def rDets(sq):
    '''Adds the necessary SQLAlchemy filters for a detection to be considered 'relevent'. ie. non-static, not deleted and of sufficient confidence.'''
    return sq.filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                .filter(Detection.static==False)\
                .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))

def generate_raw_image_hash(filename):
    '''Generates a hash of an image with no EXIF data in a format compatable with the front end or generates a hash of a video.'''
    
    if filename.endswith('.AVI') or filename.endswith('.MP4') or filename.endswith('.avi') or filename.endswith('.mp4') or filename.endswith('.mov') or filename.endswith('.MOV'):
        hash = hashlib.md5(open(filename, "rb").read()).hexdigest()
    else:
        output=io.BytesIO()
        with open(filename, "rb") as f:
            piexif.insert(piexif.dump({'0th': {}, '1st': {}, 'Exif': {}, 'GPS': {}, 'Interop': {}, 'thumbnail': None}),f.read(),output)
            hash = hashlib.md5(output.getbuffer()).hexdigest()
        
    return hash

@celery.task(bind=True,max_retries=5,ignore_result=True)
def calculateChunkHashes(self,chunk):
    '''Partner function to calculateTrapgroupHashes. Allows further parallisation.'''

    try:
        images = db.session.query(Image).filter(Image.id.in_(chunk)).distinct().all()
        for image in images:
            try:
                with tempfile.NamedTemporaryFile(delete=True, suffix='.JPG') as temp_file:
                    GLOBALS.s3client.download_file(Bucket=Config.BUCKET, Key=image.camera.path+'/'+image.filename, Filename=temp_file.name)
                    try:
                        image.hash = generate_raw_image_hash(temp_file.name)
                    except:
                        pass
            except:
                pass
        db.session.commit()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

@celery.task(bind=True,max_retries=5,ignore_result=True)
def calculateTrapgroupHashes(self,trapgroup_id):
    '''Temporary function to allow massive parallisation of hash calculation.'''
    
    try:
        pool = Pool(processes=4)
        images = [r[0] for r in db.session.query(Image.id).join(Camera).filter(Camera.trapgroup_id==trapgroup_id).distinct().all()]
        for chunk in chunker(images,200):
            pool.apply_async(calculateChunkHashes,(chunk,))
        pool.close()
        pool.join()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

def stringify_timestamp(timestamp, download=False):
    '''Cleanly returns a string value for a timestamp'''
    try:
        if download:
            return timestamp.strftime("%Y%m%d_%H%M%S")
        else:
            return timestamp.strftime("%Y/%m/%d %H:%M:%S")
    except:
        return 'None'

def numify_timestamp(timestamp):
    '''Cleanly returns a numeric value for a timestamp'''
    try:
        return (timestamp-datetime(1970,1,1)).total_seconds()
    except:
        return 0

def fire_up_instances(queue,instance_count):
    ''' Function to manually fire up extra instances when needed'''

    ec2 = boto3.resource('ec2', region_name=Config.AWS_REGION)
    client = boto3.client('ec2',region_name=Config.AWS_REGION)

    if queue in Config.QUEUES.keys():
        ami = Config.QUEUES[queue]['ami']
        instances = Config.QUEUES[queue]['instances']
        user_data = Config.QUEUES[queue]['user_data']
        idle_multiplier = Config.IDLE_MULTIPLIER[queue]
        instance_rates = Config.INSTANCE_RATES[queue]
        git_pull = True
        subnet = Config.PUBLIC_SUBNET_ID
    else:
        classifier = db.session.query(Classifier).filter(Classifier.queue==queue).first()
        ami = classifier.ami_id
        instances = Config.GPU_INSTANCE_TYPES
        user_data = Config.CLASSIFIER['user_data']
        idle_multiplier = Config.IDLE_MULTIPLIER['classification']
        instance_rates = Config.INSTANCE_RATES['classification']
        git_pull = False
        subnet = Config.PRIVATE_SUBNET_ID
    
    launch_instances(queue,ami,user_data,instance_count,idle_multiplier,ec2,instances,instance_rates,git_pull,subnet)

    return True

def inspect_celery(include_spam=False,include_reserved=False,include_scheduled=False):
    ''' Funcion to manually inspect the running celery tasks'''
    inspector = celery.control.inspect()
    spam = ['importImages','.detection','.classify','runClassifier','processCameraStaticDetections', 'process_video_batch','processStaticWindow', 
            'segment_and_pose', 'miewid_prepare', 'calculate_individual_similarity','calculate_hotspotter_similarity', 'calculate_miewid_similarity', 'generateDetections', 'archive_images', 'archive_empty_images',
            'archive_videos', 'group_cameras', 'updateTrapgroupStaticDetections', 'extrapolate_timestamps', 'classifyTrapgroup', 
            'updateTrapgroupDetectionRatings', 'extract_zip', 'prep_required_images', 'depth_estimate']
    if include_spam: spam = []

    print('//////////////////////Active tasks://////////////////////')
    print('{:{}}{:{}}{:{}}{:{}}{:{}}'.format(
                    'ID',40,
                    'Function',36,
                    'Worker',36,
                    'Time Start',29,
                    '  Kwargs',50
    ))
    inspector_active = inspector.active()
    for worker in inspector_active:
        for task in inspector_active[worker]:
            if not any(name in task['name'] for name in spam):
                time_start = str(datetime.fromtimestamp(task['time_start']))
                name = task['name'].split('.')[-1]
                hostname = task['hostname'].split('@')[-1]
                if 'importImages' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  survey_id={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]['survey_id']))
                elif '.detection' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]))
                elif 'runClassifier' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  cameragroup_ids={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['cameragroup_ids']))
                elif 'process_video_batch' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['dirpath']))
                elif 'prepTask' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  task_id={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['task_id']))
                elif '.classifyTask' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']))
                elif '.classifyTrapgroup' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']))
                elif '.classify_survey' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']))
                elif '.classify' in task['name']:
                    batch = task['kwargs']['batch']
                    detection_id=batch['detection_ids'][0]
                    image_id=batch['detections'][detection_id]['image_id']
                    path = batch['images'][image_id]
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,path))
                elif 'segment_and_pose' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]))
                elif 'miewid_prepare' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]))
                elif 'calculate_hotspotter_similarity' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]['query_ids']))
                elif 'calculate_miewid_similarity' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]['query_ids']))
                elif 'generateDetections' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]['dirpath']))
                elif 'handleTaskEdit' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  task_id={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['task_id']))
                elif 'edit_survey_files' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  survey_id={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['survey_id']))
                elif 'edit_survey' in task['name']:
                    print('{:{}}{:{}}{:{}}{:{}}  survey_id={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['survey_id']))
                elif 'depth_estimate' in task['name']:
                    cg_id = task['kwargs']['cameragroup_id']
                    batch_index = task['kwargs']['batch_index']
                    batch_count = task['kwargs']['batch_count']
                    nr_items = len(task['kwargs']['trap_items'])
                    print('{:{}}{:{}}{:{}}{:{}}  cameragroup_id={}, batch_index={}, batch_count={}, nr_items={}'.format(task['id'],40,name,36,hostname,36,time_start,29,cg_id,batch_index,batch_count,nr_items))
                else:
                    print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']))

    if include_reserved:
        print('')
        print('')
        print('')
        print('//////////////////////Reserved tasks://////////////////////')
        print('{:{}}{:{}}{:{}}{:{}}{:{}}'.format(
                        'ID',40,
                        'Function',36,
                        'Worker',36,
                        'Time Start',29,
                        '  Kwargs',50
        ))
        inspector_reserved = inspector.reserved()
        for worker in inspector_reserved:
            for task in inspector_reserved[worker]:
                if not any(name in task['name'] for name in spam):
                    time_start = str(datetime.fromtimestamp(task['time_start'])) if task['time_start'] else 'None'
                    name = task['name'].split('.')[-1]
                    hostname = task['hostname'].split('@')[-1]
                    if 'importImages' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  survey_id={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]['survey_id']))
                    elif '.detection' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]))
                    elif 'runClassifier' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  cameragroup_ids={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['cameragroup_ids']))
                    elif 'process_video_batch' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['dirpath']))
                    elif 'prepTask' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  task_id={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['task_id']))
                    elif '.classifyTask' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']))
                    elif '.classifyTrapgroup' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']))
                    elif '.classify_survey' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']))
                    elif '.classify' in task['name']:
                        batch = task['kwargs']['batch']
                        detection_id=batch['detection_ids'][0]
                        image_id=batch['detections'][detection_id]['image_id']
                        path = batch['images'][image_id]
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,path))
                    elif 'segment_and_pose' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]))
                    elif 'miewid_prepare' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]))
                    elif 'calculate_hotspotter_similarity' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]['query_ids']))
                    elif 'calculate_miewid_similarity' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]['query_ids']))
                    elif 'generateDetections' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['batch'][0]['dirpath']))
                    elif 'handleTaskEdit' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  task_id={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['task_id']))
                    elif 'edit_survey_files' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  survey_id={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['survey_id']))
                    elif 'edit_survey' in task['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  survey_id={}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']['survey_id']))
                    else:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(task['id'],40,name,36,hostname,36,time_start,29,task['kwargs']))

    if include_scheduled:
        inspector_scheduled = inspector.scheduled()
        print('')
        print('')
        print('')
        print('//////////////////////Scheduled tasks://////////////////////')
        print('{:{}}{:{}}{:{}}{:{}}{:{}}'.format(
                        'ID',40,
                        'Function',36,
                        'Worker',36,
                        'ETA',29,
                        '  Kwargs',50
        ))

        for worker in inspector_scheduled:
            for task in inspector_scheduled[worker]:
                request = task['request']
                if not any(name in request['name'] for name in spam):
                    eta = datetime.fromisoformat(task['eta']).strftime("%Y-%m-%d %H:%M:%S.%f")
                    name = request['name'].split('.')[-1]
                    hostname = request['hostname'].split('celery@')[-1]
                    if 'importImages' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  survey_id={}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['batch'][0]['survey_id']))
                    elif '.detection' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['batch'][0]))
                    elif 'runClassifier' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  cameragroup_ids={}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['cameragroup_ids']))
                    elif 'process_video_batch' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['dirpath']))
                    elif 'prepTask' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  task_id={}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['task_id']))
                    elif '.classifyTask' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']))
                    elif '.classifyTrapgroup' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']))
                    elif '.classify_survey' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']))
                    elif '.classify' in request['name']:
                        batch = request['kwargs']['batch']
                        detection_id=batch['detection_ids'][0]
                        image_id=batch['detections'][detection_id]['image_id']
                        path = batch['images'][image_id]
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,path))
                    elif 'segment_and_pose' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['batch'][0]))
                    elif 'miewid_prepare' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['batch'][0]))
                    elif 'calculate_hotspotter_similarity' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['batch'][0]['query_ids']))
                    elif 'calculate_miewid_similarity' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['batch'][0]['query_ids']))
                    elif 'generateDetections' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['batch'][0]['dirpath']))
                    elif 'handleTaskEdit' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  task_id={}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['task_id']))
                    elif 'edit_survey_files' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  survey_id={}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['survey_id']))
                    elif 'edit_survey' in request['name']:
                        print('{:{}}{:{}}{:{}}{:{}}  survey_id={}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']['survey_id']))
                    else:
                        print('{:{}}{:{}}{:{}}{:{}}  {}'.format(request['id'],40,name,36,hostname,36,eta,29,request['kwargs']))

    return True

def format_count(count):
    '''Formats counts for display.'''
    if count>=1000000:
        return str(round((count/1000000),2))+'M'
    else:
        return '{:,}'.format(count).replace(',', ' ')

# def required_images(cluster,relevent_classifications,transDict):
#     '''
#     Returns the required images for a specified cluster.
    
#         Parameters:
#             cluster (Cluster): Cluster that the required images are needed for
#             relevent_classifications (list): The list of tagging-level relevent classifications for a cluster
#             transDict (dict): The translation dictionary between child labels and the relevent classifications
#     '''
    
#     sortedImages = db.session.query(Image).filter(Image.clusters.contains(cluster)).order_by(desc(Image.detection_rating)).all()
#     classifier_id = db.session.query(Classifier.id).join(Survey).join(Task).filter(Task.id==cluster.task_id).first()[0]

#     species = db.session.query(Detection.classification)\
#                         .join(Image)\
#                         .join(ClassificationLabel,ClassificationLabel.classification==Detection.classification) \
#                         .filter(ClassificationLabel.classifier_id==classifier_id) \
#                         .filter(Detection.class_score>ClassificationLabel.threshold) \
#                         .filter(Image.clusters.contains(cluster))\
#                         .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
#                         .filter(Detection.static==False)\
#                         .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
#                         .filter(Detection.classification!=None)\
#                         .filter(Detection.classification.in_(relevent_classifications))\
#                         .distinct().all()
    
#     # species = db.session.query(Detection.classification)\
#     #                     .join(Image)\
#     #                     .join(Camera)\
#     #                     .join(Trapgroup)\
#     #                     .join(Survey)\
#     #                     .join(Classifier)\
#     #                     .filter(Image.clusters.contains(cluster))\
#     #                     .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
#     #                     .filter(Detection.static==False)\
#     #                     .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
#     #                     .filter(Detection.class_score>Classifier.threshold)\
#     #                     .filter(Detection.classification!=None)\
#     #                     .filter(Detection.classification.in_(relevent_classifications))\
#     #                     .distinct().all()

#     species = set([transDict[r[0]] for r in species])

#     required = []
#     coveredSpecies = set()
#     for image in sortedImages:
#         imageSpecies = db.session.query(Detection.classification)\
#                         .join(Image)\
#                         .join(ClassificationLabel,ClassificationLabel.classification==Detection.classification) \
#                         .filter(ClassificationLabel.classifier_id==classifier_id) \
#                         .filter(Detection.class_score>ClassificationLabel.threshold) \
#                         .filter(Detection.image_id==image.id)\
#                         .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
#                         .filter(Detection.static==False)\
#                         .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
#                         .filter(Detection.classification!=None)\
#                         .filter(Detection.classification.in_(relevent_classifications))\
#                         .distinct().all()

#         # imageSpecies = db.session.query(Detection.classification)\
#         #                 .join(Image)\
#         #                 .join(Camera)\
#         #                 .join(Trapgroup)\
#         #                 .join(Survey)\
#         #                 .join(Classifier)\
#         #                 .filter(Detection.image_id==image.id)\
#         #                 .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
#         #                 .filter(Detection.static==False)\
#         #                 .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
#         #                 .filter(Detection.class_score>Classifier.threshold)\
#         #                 .filter(Detection.classification!=None)\
#         #                 .filter(Detection.classification.in_(relevent_classifications))\
#         #                 .distinct().all()

#         imageSpecies = [transDict[r[0]] for r in imageSpecies]

#         if any(animal not in coveredSpecies for animal in imageSpecies):
#             coveredSpecies.update(imageSpecies)
#             required.append(image)
#             if coveredSpecies == species:
#                 break

#     return required

@celery.task(bind=True,max_retries=5)
def prep_required_images(self,task_id,trapgroup_id=None):
    '''Prepares the required images for every cluster in a specified task - the images that must be viewed by the 
    user based on the species contained therein.'''

    try:
        task = db.session.query(Task).get(task_id)
        taggingLevel = task.tagging_level
        isBounding = task.is_bounding
        classifier_id = task.survey.classifier_id
        dataType = task.survey.type

        if isBounding or ('-4' in taggingLevel) or ('-5' in taggingLevel) or ('-7' in taggingLevel): return True

        if '-8' in taggingLevel:
            # related cluster check

            # canditate images 
            candidate_images = db.session.query(Image.id.label('image_id'), Image.detection_rating.label('detection_rating'))\
                            .join(Cluster, Image.clusters)\
                            .filter(Cluster.task_id == task_id)\
                            .filter(Cluster.examined == False)

            if trapgroup_id: candidate_images = candidate_images.join(Camera).filter(Camera.trapgroup_id==trapgroup_id)
            candidate_images = candidate_images.distinct().subquery()

            #################################related clusters and associated classifications#####################
            # the present classifications in each image
            imageClassificationSQ = rDets(db.session.query(\
                                            candidate_images.c.image_id.label('image_id'),\
                                            candidate_images.c.detection_rating.label('detection_rating'),\
                                            Detection.classification.label('classification')\
                                        )\
                                        .join(Detection,Detection.image_id==candidate_images.c.image_id))\
                                        .join(ClassificationLabel,and_(ClassificationLabel.classification==Detection.classification,ClassificationLabel.classifier_id==classifier_id)) \
                                        .filter(Detection.class_score>ClassificationLabel.threshold) \
                                        .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType])\
                                        .distinct(candidate_images.c.image_id,Detection.classification)\
                                        .subquery()

            # the start and end times for each cluster
            clusterTimestampsSQ = db.session.query(\
                                    Cluster.id.label('cluster_id'),\
                                    func.min(Image.corrected_timestamp).label('start_time'),\
                                    func.max(Image.corrected_timestamp).label('end_time'),\
                                    Camera.trapgroup_id.label('trapgroup_id')\
                                )\
                                .join(Image,Cluster.images)\
                                .join(Camera)\
                                .filter(Cluster.task_id==task_id)\
                                .group_by(Cluster.id)\
                                .subquery()

            Cluster1 = alias(Cluster)
            Cluster2 = alias(Cluster)
            ClusterTimestampsSQ1 = alias(clusterTimestampsSQ)
            ClusterTimestampsSQ2 = alias(clusterTimestampsSQ)
            Labelstable2 = alias(labelstable)
            Label2 = alias(Label)
            Translation2 = alias(Translation)

            Labelstable1 = db.session.query(labelstable.c.cluster_id.label('cluster_id'),labelstable.c.label_id.label('label_id'),Label.parent_id.label('parent_id'))\
                        .join(Label,labelstable.c.label_id==Label.id)\
                        .subquery()

            # the proposed classification for each cluster from related clusters
            relatedClustersSQ = db.session.query(Cluster1.c.id.label('cluster_id'),Translation2.c.classification.label('classification'))\
                                        .join(Task,Cluster1.c.task_id==Task.id)\
                                        .join(Cluster2,Cluster2.c.task_id==Task.id)\
                                        .join(ClusterTimestampsSQ1,ClusterTimestampsSQ1.c.cluster_id==Cluster1.c.id)\
                                        .join(ClusterTimestampsSQ2,ClusterTimestampsSQ2.c.cluster_id==Cluster2.c.id)\
                                        .join(Labelstable2,Labelstable2.c.cluster_id==Cluster2.c.id)\
                                        .join(Label2,Label2.c.id==Labelstable2.c.label_id)\
                                        .join(Translation2,Translation2.c.label_id==Label2.c.id)\
                                        .outerjoin(Labelstable1,\
                                            (Labelstable1.c.cluster_id == Cluster1.c.id) & \
                                            ((Labelstable2.c.label_id == Labelstable1.c.label_id) | (Labelstable2.c.label_id==Labelstable1.c.parent_id)))\
                                        .filter(Task.id==task_id)\
                                        .filter(Translation2.c.task_id==task_id)\
                                        .filter(Cluster1.c.id!=Cluster2.c.id)\
                                        .filter(ClusterTimestampsSQ1.c.trapgroup_id==ClusterTimestampsSQ2.c.trapgroup_id)\
                                        .filter(or_(\
                                            func.abs(func.timestampdiff(literal_column("SECOND"), ClusterTimestampsSQ1.c.end_time, ClusterTimestampsSQ2.c.start_time)) < Config.RELATED_CLUSTER_TIME,\
                                            func.abs(func.timestampdiff(literal_column("SECOND"), ClusterTimestampsSQ1.c.start_time, ClusterTimestampsSQ2.c.end_time)) < Config.RELATED_CLUSTER_TIME\
                                        ))\
                                        .filter(Labelstable1.c.label_id.is_(None))\
                                        .filter(~Labelstable2.c.label_id.in_([GLOBALS.nothing_id,GLOBALS.unknown_id,GLOBALS.knocked_id]))

            if trapgroup_id: relatedClustersSQ = relatedClustersSQ.filter(ClusterTimestampsSQ1.c.trapgroup_id==trapgroup_id)
            relatedClustersSQ = relatedClustersSQ.distinct(Cluster1.c.id,Translation2.c.classification).subquery()

            # The ranked images (based on detection rating) for each classification in a cluster
            requiredImagesSQ = db.session.query(\
                                            Cluster.id.label('cluster_id'),\
                                            imageClassificationSQ.c.classification.label('classification'),\
                                            Image.id.label('image_id'),\
                                            func.row_number().over(
                                                partition_by=[Cluster.id, imageClassificationSQ.c.classification],
                                                order_by=imageClassificationSQ.c.detection_rating.desc()
                                            ).label("rank")
                                        )\
                                        .join(Image,Cluster.images)\
                                        .join(relatedClustersSQ,relatedClustersSQ.c.cluster_id==Cluster.id)\
                                        .join(imageClassificationSQ,(imageClassificationSQ.c.image_id==Image.id) & (imageClassificationSQ.c.classification==relatedClustersSQ.c.classification))\
                                        .filter(Cluster.task_id==task_id)\
                                        .filter(Cluster.examined==False)
            
            if trapgroup_id: requiredImagesSQ = requiredImagesSQ.join(Camera).filter(Camera.trapgroup_id==trapgroup_id)
            requiredImagesSQ = requiredImagesSQ.subquery()

            # The concatonated images for each cluster (based on related cluster classifications)
            classificationImagesSQ = db.session.query(
                requiredImagesSQ.c.cluster_id.label('cluster_id'),
                func.group_concat(
                    distinct(requiredImagesSQ.c.image_id)
                ).label('image_ids')
            ).filter(requiredImagesSQ.c.rank <= 3).group_by(requiredImagesSQ.c.cluster_id).subquery()

            #################################Quantile images for clusters where they are missing the proposed classification#####################
            # Split each clusters images into 5 equal quantiles
            # We need rDets here to ensure that the chosen quantile images indeed have detections
            if trapgroup_id:
                rDetsSQ = rDets(db.session.query(Image).join(Detection).join(Camera).filter(Camera.trapgroup_id==trapgroup_id)).distinct(Image.id).subquery()
            else:
                rDetsSQ = rDets(db.session.query(Image).join(Detection).join(Camera).join(Trapgroup).filter(Trapgroup.survey_id==task.survey_id)).distinct(Image.id).subquery()
            
            clusterQuantileSQ = db.session.query(
                                            Cluster.id.label("cluster_id"),
                                            Image.id.label("image_id"),
                                            func.ntile(5).over(
                                                partition_by=Cluster.id,
                                                order_by=Image.corrected_timestamp
                                            ).label("quantile_bin")
                                        )\
                                        .join(Image, Cluster.images)\
                                        .join(rDetsSQ,rDetsSQ.c.id==Image.id)\
                                        .filter(Cluster.task_id==task_id)\
                                        .filter(Cluster.examined==False)
            
            if trapgroup_id: clusterQuantileSQ = clusterQuantileSQ.join(Camera).filter(Camera.trapgroup_id==trapgroup_id)
            clusterQuantileSQ = clusterQuantileSQ.subquery()

            # now apply a row number to each ordered image in each quantile
            clusterOrderSQ = db.session.query(
                                            clusterQuantileSQ.c.cluster_id.label("cluster_id"),
                                            clusterQuantileSQ.c.image_id.label("image_id"),
                                            func.row_number().over(
                                                partition_by=[clusterQuantileSQ.c.cluster_id, clusterQuantileSQ.c.quantile_bin],
                                                order_by=clusterQuantileSQ.c.quantile_bin
                                            ).label("row_num")
                                        ).subquery()

            # request the first image from each quantile
            quantilesSQ = db.session.query(
                                            clusterOrderSQ.c.cluster_id.label('cluster_id'),
                                            func.group_concat(
                                                distinct(clusterOrderSQ.c.image_id)
                                            ).label('image_ids')
                                        )\
                                        .filter(clusterOrderSQ.c.row_num == 1)\
                                        .group_by(clusterOrderSQ.c.cluster_id)\
                                        .subquery()

            #################################Now join our clusters to both and prioritise classification-based options#####################
            requiredImages = db.session.query(
                                            Cluster.id,
                                            func.coalesce(
                                                    classificationImagesSQ.c.image_ids,  # If classification-based images exist, use them
                                                    quantilesSQ.c.image_ids  # Otherwise, fallback to quantile-based images
                                            )
                                        )\
                                        .outerjoin(classificationImagesSQ,classificationImagesSQ.c.cluster_id==Cluster.id)\
                                        .join(quantilesSQ,quantilesSQ.c.cluster_id==Cluster.id)\
                                        .filter(Cluster.task_id==task_id)\
                                        .filter(Cluster.examined==False)\
                                        .distinct().all()

        else:
            # info tag level needs to be handled correctly
            taggingLevel = taggingLevel.replace('-2,','')

            if int(taggingLevel) > 0:
                # We are interested in the images containing the launched species and it's children
                label = db.session.query(Label).get(int(taggingLevel))
                names = [label.description]
                ids = [label.id]
                names, ids = addChildLabels(names,ids,label,task_id)
                relevent_classifications = [r[0] for r in db.session.query(Translation.classification)\
                                                    .filter(Translation.label_id.in_(ids))\
                                                    .filter(Translation.task_id==task_id)\
                                                    .filter(Translation.label_id!=GLOBALS.nothing_id)\
                                                    .filter(~Translation.classification.in_(['nothing','unknown']))\
                                                    .distinct().all()]
            else:
                # We are interested in all non-nothing and user-ignored classifications
                relevent_classifications = [r[0] for r in db.session.query(Translation.classification)\
                                                    .filter(Translation.task_id==task_id)\
                                                    .filter(Translation.label_id!=GLOBALS.nothing_id)\
                                                    .filter(~Translation.classification.in_(['nothing','unknown']))\
                                                    .distinct().all()]

            # canditate images 
            candidate_images = db.session.query(Image.id.label('image_id'), Image.detection_rating.label('detection_rating'))\
                            .join(Cluster, Image.clusters)\
                            .filter(Cluster.task_id == task_id)\
                            .filter(Cluster.examined == False)

            if trapgroup_id: candidate_images = candidate_images.join(Camera).filter(Camera.trapgroup_id==trapgroup_id)
            candidate_images = candidate_images.distinct().subquery()

            # Here we determine the classifications visible in each image
            imageClassificationSQ = rDets(db.session.query(
                                            candidate_images.c.image_id.label('image_id'),
                                            candidate_images.c.detection_rating.label('detection_rating'),
                                            Detection.classification.label('classification')
                                        )\
                                        .join(Detection,Detection.image_id==candidate_images.c.image_id))\
                                        .join(ClassificationLabel,and_(ClassificationLabel.classification==Detection.classification,ClassificationLabel.classifier_id==classifier_id)) \
                                        .filter(Detection.class_score>ClassificationLabel.threshold) \
                                        .filter(Detection.classification.in_(relevent_classifications))\
                                        .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.CLASSIFICATION_DET_AREA[dataType])\
                                        .distinct(candidate_images.c.image_id,Detection.classification)\
                                        .subquery()

            # Here we find the ranked images (based on detection rating) for each classification in a cluster
            requiredImagesSQ = db.session.query(\
                                            Cluster.id.label('cluster_id'),\
                                            imageClassificationSQ.c.classification.label('classification'),\
                                            Image.id.label('image_id'),\
                                            func.row_number().over(
                                                partition_by=[Cluster.id, imageClassificationSQ.c.classification],
                                                order_by=imageClassificationSQ.c.detection_rating.desc()
                                            ).label("rank")
                                        )\
                                        .join(Image,Cluster.images)\
                                        .join(imageClassificationSQ,imageClassificationSQ.c.image_id==Image.id)\
                                        .filter(Cluster.task_id==task_id)\
                                        .filter(Cluster.examined==False)
            
            if trapgroup_id: requiredImagesSQ = requiredImagesSQ.join(Camera).filter(Camera.trapgroup_id==trapgroup_id)
            requiredImagesSQ = requiredImagesSQ.subquery()

            # Here we select the the pool of top images for each cluster
            requiredImages = db.session.query(
                requiredImagesSQ.c.cluster_id,
                func.group_concat(func.distinct(requiredImagesSQ.c.image_id))
            ).filter(requiredImagesSQ.c.rank == 1).group_by(requiredImagesSQ.c.cluster_id).all()

        # Prepare the list of dictionaries for bulk insert
        insert_values = []
        for row in requiredImages:
            cluster_id = row[0]
            for image_id in row[1].split(','):
                insert_values.append({"cluster_id": cluster_id, "image_id": int(image_id)})

        # Perform bulk insert
        db.session.execute(insert(requiredimagestable), insert_values)
        
        db.session.commit()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()
    
    return True

def create_er_api_dict(group):
    return dict(zip(group['api_key'], group['er_id']))

def updateEarthRanger(task_id):
    ''' Function for syncing to Earth Ranger Report a task is complete'''
    task = db.session.query(Task).get(task_id)
    if task:
        organisation_id = task.survey.organisation_id
        er_integrations = db.session.query(EarthRanger).filter(EarthRanger.organisation_id==organisation_id).all()
        if len(er_integrations) > 0:

            # Get all species of interest and their api keys
            er_species_api = {}
            er_species = []
            for er_integration in er_integrations:
                if er_integration.label not in er_species_api.keys():
                    er_species_api[er_integration.label] = []
                    er_species.append(er_integration.label)
                er_species_api[er_integration.label].append(er_integration.api_key)

            # Get applicable data to send to EarthRanger
            labels = db.session.query(Label).filter(Label.description.in_(er_species)).filter(Label.task_id==task_id).all()
            label_list = []
            parent_children = {}
            for label in labels:
                label_list.append(label.id)
                child_labels = []
                child_labels = addKids(child_labels,label,task_id)
                if len(child_labels) > 0:
                    parent_children[label.description] = []
                for child_label in child_labels:
                    label_list.append(child_label.id)
                    parent_children[label.description].append(child_label.description)
                    if child_label.description not in er_species_api.keys():
                        er_species_api[child_label.description] = er_species_api[label.description]
                    else:
                        er_species_api[child_label.description].extend(er_species_api[label.description])
                    if child_label.description not in er_species:
                        er_species.append(child_label.description)

            sq1 = rDets(db.session.query(Labelgroup.id.label('labelgroup_id'), Label.description.label('species'), Image.id.label('image_id'))\
                                        .join(Label,Labelgroup.labels)\
                                        .join(Detection)\
                                        .join(Image)\
                                        .filter(Labelgroup.task_id == task_id)\
                                        .filter(Labelgroup.labels.any(Label.id.in_(label_list)))).subquery()

            sq2 = db.session.query(sq1.c.image_id.label('image_id'), sq1.c.species.label('species'), func.count(distinct(sq1.c.labelgroup_id)).label('count'))\
                                        .group_by(sq1.c.image_id, sq1.c.species)\
                                        .subquery()

            df = pd.read_sql(rDets(db.session.query(
                            Cluster.id.label('cluster_id'),
                            Cluster.notes.label('notes'),
                            Image.corrected_timestamp.label('timestamp'),
                            Trapgroup.tag.label('trapgroup_tag'),
                            Trapgroup.latitude.label('trapgroup_lat'),
                            Trapgroup.longitude.label('trapgroup_lon'),
                            Tag.description.label('tag'),
                            sq2.c.species.label('species'),
                            sq2.c.count.label('count'),
                            Image.filename.label('filename'),
                            Camera.path.label('path'),
                            Image.detection_rating.label('detection_rating'),
                            ERangerID.id.label('er_id'),
                            ERangerID.api_key.label('api_key'),
                            Detection.id.label('detection_id')
                        )\
                        .outerjoin(ERangerID)\
                        .join(Image, Cluster.images)\
                        .join(Camera)\
                        .join(Trapgroup)\
                        .join(Detection)\
                        .join(Labelgroup)\
                        .join(Label, Labelgroup.labels)\
                        .outerjoin(Tag, Labelgroup.tags)\
                        .join(sq2,sq2.c.image_id==Image.id)\
                        .filter(sq2.c.species.in_(er_species))\
                        .filter(Cluster.task_id == task_id)\
                        .filter(Labelgroup.task_id == task_id)\
                        .filter(Labelgroup.labels.any(Label.id.in_(label_list)))).statement,db.session.bind)

            if len(df) == 0:
                return True

            # add individuals which don't want to outer join
            df2 = pd.read_sql(db.session.query(Detection.id.label('detection_id'),Individual.name.label('individual'))\
                                        .join(Individual,Detection.individuals)\
                                        .filter(Individual.tasks.contains(task))\
                                        .filter(Individual.species.in_(er_species)).statement,db.session.bind)
            df = pd.merge(df, df2, on=['detection_id'], how='outer')

            grouped_dict = df.groupby('cluster_id').apply(create_er_api_dict)
            df['er_id_dict'] = df['cluster_id'].map(grouped_dict)
            df['tag'] = df['tag'].fillna('None')
            df['individual'] = df['individual'].fillna('None')
            df = df.sort_values(by=['cluster_id','species','detection_rating'], ascending=False)
            df = df.groupby(['cluster_id','species','trapgroup_tag','trapgroup_lat','trapgroup_lon']).agg({
                'timestamp':'min',
                'tag': lambda x: x.unique().tolist(),
                'individual': lambda x: x.unique().tolist(),
                'notes': 'first',
                'count':'max',
                'filename': 'first', # Highest detection rating
                'path': 'first',
                'er_id_dict': 'first'
            }).reset_index()
            df['tag'] = df['tag'].apply(lambda x: [] if x == ['None'] else x)
            df['individual'] = df['individual'].apply(lambda x: [] if x == ['None'] else x)

            # Handle clusters that contain multiple species that contains labels from parent and children of parent
            duplicate_clusters = df[df.duplicated(subset=['cluster_id'], keep=False)]
            for cluster_id, group in duplicate_clusters.groupby(['cluster_id']):
                for parent, children in parent_children.items():
                    if parent in group['species'].unique():
                        for child in children:
                            if child in group['species'].unique():
                                parent_filter = (df['cluster_id'] == cluster_id) & (df['species'] == parent)
                                child_filter = (df['cluster_id'] == cluster_id) & (df['species'] == child)
                                df.loc[parent_filter, 'count'] += float(df.loc[child_filter, 'count'])
                                df = df.drop(df[child_filter].index)

            # Send data to EarthRanger
            tf = timezonefinder.TimezoneFinder()
            er_url = 'https://sensors.api.gundiservice.org/v2/events/'

            for index, row in df.iterrows():
                if pd.isnull(row['timestamp']):
                    # row['timestamp'] = datetime.utcnow()
                    continue

                if row['trapgroup_lat'] != 0 and row['trapgroup_lon'] != 0:
                    tz = tf.timezone_at(lng=row['trapgroup_lon'], lat=row['trapgroup_lat'])
                    if tz:
                        row['timestamp'] = pytz.timezone(tz).localize(row['timestamp'])
                    else:
                        row['timestamp'] = row['timestamp'].replace(tzinfo=pytz.UTC)
                else:
                    row['timestamp'] = row['timestamp'].replace(tzinfo=pytz.UTC)

                if row['species'] in er_species_api.keys():
                    er_api_keys = er_species_api[row['species']]
                    for er_api_key in er_api_keys:
                        if (er_api_key in row['er_id_dict'].keys()) and (row['er_id_dict'][er_api_key]):
                            # Update report
                            update_existing_er_report(row,er_api_key,row['er_id_dict'][er_api_key])
                        else:
                            # Create a new report
                            create_new_er_report(row,er_api_key,er_url)

    db.session.commit()

    return True

def update_existing_er_report(row,er_api_key,er_object_id):
    '''Updates the existing Earth Ranger report for a cluster'''

    payload = {
        "recorded_at": row['timestamp'].isoformat(),
        "title": row['species'].capitalize() + " Detected",
        "location": {
            "lat": row['trapgroup_lat'],
            "lon": row['trapgroup_lon']
        },
        "event_details": { 
            "location": row['trapgroup_tag'],
            "species": row['species'].lower(),
            "tags": row['tag'],
            "group_size": row['count']
        }
    }

    if ('notes' in row.keys()) and row['notes']: payload['event_details']['comments'] = row['notes']
    if ('individual' in row.keys()) and row['individual']: payload['event_details']['individuals'] = row['individual']

    # Set header
    er_header_json = {
        'Content-Type': 'application/json',
        'apikey': er_api_key
    }

    # Patch payload to EarthRanger
    update_url = 'https://sensors.api.gundiservice.org/v2/events/' + er_object_id + '/'
    retry = True
    attempts = 0
    max_attempts = 10
    while retry and (attempts < max_attempts):
        attempts += 1
        try:
            response = requests.patch(update_url, headers=er_header_json, json=payload)
            assert response.status_code == 200
            retry = False
        except:
            retry = True

    if response.status_code == 200:
        if Config.DEBUGGING: app.logger.info('Event updated in EarthRanger: {}'.format(er_object_id))
    else:
        if Config.DEBUGGING: app.logger.info('Error updating event in EarthRanger: {}'.format(response.status_code))
    
    return True

def create_new_er_report(row,er_api_key,er_url):
    '''Creates a new report in EarthRanger.'''

    payload = {
        "source": str(row['cluster_id']),
        "title": row['species'].capitalize() + " Detected",
        "event_type": "traptagger_integration",
        "recorded_at": row['timestamp'].isoformat(),
        "location": {
            "lat": row['trapgroup_lat'],
            "lon": row['trapgroup_lon']
        },
        "event_details": { 
            "location": row['trapgroup_tag'],
            "species": row['species'].lower(),
            "tags": row['tag'],
            "group_size": row['count']
        }
    }

    if ('notes' in row.keys()) and row['notes']: payload['event_details']['comments'] = row['notes']
    if ('individual' in row.keys()) and row['individual']: payload['event_details']['individuals'] = row['individual']

    # Set headers
    er_header_json = {
        'Content-Type': 'application/json',
        'apikey': er_api_key
    }
    er_header_img = {
        'apikey': er_api_key
    }

    # Post payload to EarthRanger
    retry = True
    attempts = 0
    max_attempts = 10
    while retry and (attempts < max_attempts):
        attempts += 1
        try:
            response = requests.post(er_url, headers=er_header_json, json=payload)
            assert response.status_code == 200 and response.json()['object_id']
            retry = False
        except:
            retry = True

    # Dowload image from S3 and send blob to EarthRanger
    if response.status_code == 200 and response.json()['object_id']:
        if Config.DEBUGGING: app.logger.info('Event posted to EarthRanger: {}'.format(payload['source']))

        object_id = response.json()['object_id']

        try:
            er_id = ERangerID(id=object_id,api_key=er_api_key,cluster_id=row['cluster_id'])
            db.session.add(er_id)

            splits = row['path'].split('/')
            splits[0] = splits[0] + '-comp'
            comp_path = '/'.join(splits)
            image_key = comp_path+'/'+row['filename']
            er_url_img = er_url + object_id + '/attachments/'

            with tempfile.NamedTemporaryFile(delete=True, suffix='.jpg') as temp_file:
                try:
                    GLOBALS.s3client.download_file(Bucket=Config.BUCKET, Key=image_key, Filename=temp_file.name)
                except:
                    if Config.DEBUGGING: app.logger.info('Error downloading image from S3: {}'.format(image_key))
                    return True

                files = {'file1': open(temp_file.name, 'rb')}

                retry_img = True
                attempts_img = 0
                max_attempts_img = 10
                while retry_img and (attempts_img < max_attempts_img):
                    attempts_img += 1
                    try:
                        response_img = requests.post(er_url_img, headers=er_header_img, files=files)
                        assert response_img.status_code == 200 and response_img.json()['object_id']
                        retry_img = False
                    except:
                        retry_img = True

                if response_img.status_code == 200 and response_img.json()['object_id']:
                    if Config.DEBUGGING: app.logger.info('Image posted to EarthRanger: {}'.format(row['filename']))
                else:
                    if Config.DEBUGGING: app.logger.info('Error posting image to EarthRanger: {}'.format(response.status_code))
        except:
            if Config.DEBUGGING: app.logger.info('Error posting image to EarthRanger: Duplicate object ID')
    else:
        if Config.DEBUGGING: app.logger.info('Error posting event to EarthRanger: {}'.format(response.status_code))
    
    return True

@celery.task(bind=True,max_retries=5,ignore_result=True)
def mask_area(self, image_id, task_id, masks, user_id,query_limit=20000):
    ''' Create masks and mask detections in a specified area of an image. '''

    try:
        image = db.session.query(Image).get(image_id)
        trapgroup = image.camera.trapgroup
        cameragroup = image.camera.cameragroup
        trapgroup_id = trapgroup.id

        if trapgroup and cameragroup:
            # Validate & create masks
            for mask in masks:
                poly_coords = mask['poly_coords']
                poly_string = 'POLYGON(('
                for coord in poly_coords:
                    if round(coord[0],2) == 0 or coord[0] < 0 : coord[0] = 0
                    if round(coord[1],2) == 0 or coord[1] < 0: coord[1] = 0
                    if round(coord[0],2) == 1 or coord[0] > 1: coord[0] = 1
                    if round(coord[1],2) == 1 or coord[1] > 1: coord[1] = 1
                    poly_string += str(coord[0]) + ' ' + str(coord[1]) + ','
                poly_string = poly_string[:-1] + '))'

                poly_area = db.session.query(func.ST_Area(func.ST_GeomFromText(poly_string))).first()[0]
                if poly_area > Config.MIN_MASK_AREA:
                    check = db.session.query(Mask).filter(Mask.shape==poly_string).filter(Mask.cameragroup_id==cameragroup.id).first()
                    if not check:
                        new_mask = Mask(shape=poly_string,cameragroup_id=cameragroup.id,user_id=user_id)
                        db.session.add(new_mask)

            # Mask detections
            polygon = func.ST_GeomFromText(func.concat('POLYGON((',
                                      Detection.left, ' ', Detection.top, ', ',
                                      Detection.left, ' ', Detection.bottom, ', ',
                                      Detection.right, ' ', Detection.bottom, ', ',
                                      Detection.right, ' ', Detection.top, ', ',
                                      Detection.left, ' ', Detection.top, '))'), 32734)

            while True:
                detections = db.session.query(Detection)\
                                        .join(Image)\
                                        .join(Camera)\
                                        .join(Cameragroup)\
                                        .join(Mask)\
                                        .filter(Cameragroup.id==cameragroup.id)\
                                        .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                                        .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
                                        .filter(Detection.source!='user')\
                                        .filter(func.ST_Contains(Mask.shape, polygon))\
                                        .distinct().limit(query_limit).all()
                
                if not detections: break

                images = []
                for detection in detections:
                    detection.status = 'masked'
                    images.append(detection.image)
                    if Config.DEBUGGING: app.logger.info('Masking detection {}'.format(detection.id))
                db.session.commit()

                for image in set(images):
                    image.detection_rating = detection_rating(image)
                db.session.commit()
            
            re_evaluate_trapgroup_examined(trapgroup.id,task_id)

        trapgroup = db.session.query(Trapgroup).get(trapgroup_id)
        trapgroup.processing = False
        trapgroup.active = True
        GLOBALS.redisClient.lrem('trapgroups_'+str(trapgroup.survey_id),0,trapgroup.id)
        GLOBALS.redisClient.rpush('trapgroups_'+str(trapgroup.survey_id),trapgroup.id) 
        db.session.commit()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()
    
    return True


def update_masks(survey_id,removed_masks,added_masks,edited_masks,user_id,query_limit=20000):
    '''Updates the masks for a survey.'''

    survey = db.session.query(Survey).get(survey_id)
    survey.status = 'Processing'
    db.session.commit()

    # Remove masks
    db.session.query(Mask).filter(Mask.id.in_(removed_masks)).delete(synchronize_session=False)

    # Add masks
    for mask in added_masks:
        poly_coords = mask['coords']
        poly_string = 'POLYGON(('
        for coord in poly_coords:
            if round(coord[0],2) == 0 or coord[0] < 0 : coord[0] = 0
            if round(coord[1],2) == 0 or coord[1] < 0: coord[1] = 0
            if round(coord[0],2) == 1 or coord[0] > 1: coord[0] = 1
            if round(coord[1],2) == 1 or coord[1] > 1: coord[1] = 1
            poly_string += str(coord[0]) + ' ' + str(coord[1]) + ','
        poly_string = poly_string[:-1] + '))'
        poly_area = db.session.query(func.ST_Area(func.ST_GeomFromText(poly_string))).first()[0]
        if poly_area > Config.MIN_MASK_AREA:
            check = db.session.query(Mask).filter(Mask.shape==poly_string).filter(Mask.cameragroup_id==mask['cameragroup_id']).first()
            if not check:
                new_mask = Mask(shape=poly_string,cameragroup_id=mask['cameragroup_id'],user_id=user_id)
                db.session.add(new_mask)

    # Edit masks
    for mask in edited_masks:
        poly_coords = mask['coords']
        poly_string = 'POLYGON(('
        for coord in poly_coords:
            if round(coord[0],2) == 0 or coord[0] < 0 : coord[0] = 0
            if round(coord[1],2) == 0 or coord[1] < 0: coord[1] = 0
            if round(coord[0],2) == 1 or coord[0] > 1: coord[0] = 1
            if round(coord[1],2) == 1 or coord[1] > 1: coord[1] = 1
            poly_string += str(coord[0]) + ' ' + str(coord[1]) + ','
        poly_string = poly_string[:-1] + '))'
        poly_area = db.session.query(func.ST_Area(func.ST_GeomFromText(poly_string))).first()[0]
        if poly_area > Config.MIN_MASK_AREA:
            mask = db.session.query(Mask).get(mask['id'])
            if mask:
                mask.shape = poly_string
                mask.user_id = user_id


    # Mask detections
    polygon = func.ST_GeomFromText(func.concat('POLYGON((',
                        Detection.left, ' ', Detection.top, ', ',
                        Detection.left, ' ', Detection.bottom, ', ',
                        Detection.right, ' ', Detection.bottom, ', ',
                        Detection.right, ' ', Detection.top, ', ',
                        Detection.left, ' ', Detection.top, '))'), 32734)

    mask_query = db.session.query(Detection)\
                            .join(Image)\
                            .join(Camera)\
                            .join(Cameragroup)\
                            .join(Trapgroup)\
                            .join(Mask)\
                            .filter(Trapgroup.survey_id==survey_id)\
                            .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                            .filter(Detection.source!='user')\
                            .filter(func.ST_Contains(Mask.shape, polygon))

    while True:
        detections = mask_query.filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)).distinct().limit(query_limit).all()
        if not detections: break
        
        images = []
        for detection in detections:
            detection.status = 'masked'
            images.append(detection.image)
        db.session.commit()

        for image in set(images):
            image.detection_rating = detection_rating(image)
        db.session.commit()

    # Unmask detections
    masked_detections = mask_query.filter(Detection.status=='masked').subquery()

    unmasked_detections = db.session.query(Detection)\
                            .join(Image)\
                            .join(Camera)\
                            .join(Cameragroup)\
                            .join(Trapgroup)\
                            .outerjoin(masked_detections, masked_detections.c.id==Detection.id)\
                            .filter(Trapgroup.survey_id==survey_id)\
                            .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                            .filter(Detection.status=='masked')\
                            .filter(masked_detections.c.id==None)

    while True:
        detections = unmasked_detections.distinct().limit(query_limit).all()
        if not detections: break

        images = []
        for detection in detections:
            detection.status = 'active'
            images.append(detection.image)
        db.session.commit()

        for image in set(images):
            image.detection_rating = detection_rating(image)
        db.session.commit()
    
    return True

def setup_new_survey_permissions(survey,organisation_id,user_id,permission,annotation,detailed_access):
    '''Sets up the user permissions for a new survey.'''

    user_permission = db.session.query(UserPermissions.default, UserPermissions.annotation).filter(UserPermissions.user_id==user_id).filter(UserPermissions.organisation_id==organisation_id).first()
    if user_permission[0] != 'admin' and user_permission[0] != 'worker':
        surveyException = SurveyPermissionException(user_id=user_id, survey=survey, permission='write', annotation=user_permission[1])
        db.session.add(surveyException)

    exclude_user_ids = [user_id]
    if detailed_access:
        user_query = db.session.query(User.id, UserPermissions.default).join(UserPermissions).filter(UserPermissions.organisation_id==organisation_id).filter(UserPermissions.default!='admin').filter(~User.id.in_(exclude_user_ids)).distinct().all()
        user_default = {r[0]:r[1] for r in user_query}
        for access in detailed_access:
            exclude_user_ids.append(access['user_id'])
            annotation_access = True if access['annotation']=='1' else False
            if user_default[access['user_id']] != 'admin':
                if user_default[access['user_id']] == 'worker': 
                    newDetailedException = SurveyPermissionException(user_id=access['user_id'], survey=survey, permission='worker', annotation=annotation_access)
                else:
                    newDetailedException = SurveyPermissionException(user_id=access['user_id'], survey=survey, permission=access['permission'], annotation=annotation_access)
                db.session.add(newDetailedException)

    if permission != 'default' and annotation != 'default':
        user_query = db.session.query(User.id, UserPermissions.default).join(UserPermissions).filter(UserPermissions.organisation_id==organisation_id).filter(UserPermissions.default!='admin').filter(~User.id.in_(exclude_user_ids)).distinct().all()
        user_ids = [r[0] for r in user_query]
        user_permissions = [r[1] for r in user_query]   
        annotation_access = True if annotation== '1' else False
        for i in range(len(user_ids)):
            if user_permissions[i] == 'worker':
                newException = SurveyPermissionException(user_id=user_ids[i], survey=survey, permission='worker', annotation=annotation_access)
            else:
                newException = SurveyPermissionException(user_id=user_ids[i], survey=survey, permission=permission, annotation=annotation_access)
            db.session.add(newException)

    elif permission != 'default':
        user_query = db.session.query(User.id, UserPermissions.default, UserPermissions.annotation).join(UserPermissions).filter(UserPermissions.organisation_id==organisation_id).filter(UserPermissions.default!='admin').filter(~User.id.in_(exclude_user_ids)).distinct().all()
        user_ids = [r[0] for r in user_query]
        user_permissions = [r[1] for r in user_query]   
        user_annotations = [r[2] for r in user_query]
        for i in range(len(user_ids)):
            if user_permissions[i] != 'worker':
                newException = SurveyPermissionException(user_id=user_ids[i], survey=survey, permission=permission, annotation=user_annotations[i])
                db.session.add(newException)

    elif annotation != 'default':
        user_query = db.session.query(User.id, UserPermissions.default).join(UserPermissions).filter(UserPermissions.organisation_id==organisation_id).filter(UserPermissions.default!='admin').filter(~User.id.in_(exclude_user_ids)).distinct().all()
        user_ids = [r[0] for r in user_query]
        user_permissions = [r[1] for r in user_query]
        annotation_access = True if annotation== '1' else False
        for i in range(len(user_ids)):
            newException = SurveyPermissionException(user_id=user_ids[i], survey=survey, permission=user_permissions[i], annotation=annotation_access)
            db.session.add(newException)

    return True

def manageDownload(task_id):
    '''Kicks off the necessary download cleanup for the specified task after the download has been abandoned.'''

    resetDownloadStatus.delay(task_id=task_id)
    GLOBALS.redisClient.delete('download_ping_'+str(task_id))

    download_requests = db.session.query(DownloadRequest).filter(DownloadRequest.task_id==task_id).filter(DownloadRequest.type=='file').filter(DownloadRequest.status=='Downloading').all()
    if download_requests:
        cleanup = False
        for request in download_requests:
            if request.name == 'restore':
                user_id = request.user_id
                try:
                    download_params = json.loads(GLOBALS.redisClient.get('fileDownloadParams_'+str(task_id)+'_'+str(user_id)).decode())
                    expiry_date = request.timestamp
                    if expiry_date and datetime.utcnow() < expiry_date:
                        request.status = 'Available'
                    else:
                        cleanup = download_params['include_empties']

                        GLOBALS.redisClient.delete('fileDownloadParams_'+str(task_id)+'_'+str(user_id))
                        db.session.delete(request)
                except:
                    GLOBALS.redisClient.delete('fileDownloadParams_'+str(task_id)+'_'+str(user_id))
                    db.session.delete(request)
            else:
                db.session.delete(request)

        if cleanup:
            task = db.session.query(Task).get(task_id)
            check = db.session.query(Task.id).filter(Task.survey_id==task.survey_id).filter(Task.tagging_level=='-7').filter(Task.status.in_(['PROGRESS','PENDING'])).first()
            if not check:
                cleanup_empty_restored_images.delay(task_id=task_id)

        db.session.commit()
    
    return True

@celery.task(bind=True,max_retries=5,ignore_result=True)
def resetDownloadStatus(self,task_id,then_set=False,labels=None,include_empties=None, include_frames=None, include_video=None):
    '''Resets the image and video downloaded status to the default not-downloaded state'''
    
    try:
        task = db.session.query(Task).get(task_id)
        # if task.status=='Preparing Download': return True
        if not(then_set and task.status.lower()=='preparing download'):
            if task.status.lower() not in Config.TASK_READY_STATUSES or task.survey.status.lower() not in Config.SURVEY_READY_STATUSES: return True
            task.status = 'Processing'
            db.session.commit()

        image_sq = db.session.query(Image.id)\
                        .join(Camera)\
                        .join(Trapgroup)\
                        .filter(Trapgroup.survey_id==task.survey_id)\
                        .filter(Image.downloaded!=False)\
                        .distinct().subquery()

        db.session.execute(
            update(Image)
            .where(Image.id.in_(select(image_sq.c.id)))
            .values({'downloaded': False}),
            execution_options={
                'synchronize_session': False
            }
        )

        video_sq = db.session.query(Video.id)\
                        .join(Camera)\
                        .join(Trapgroup)\
                        .filter(Trapgroup.survey_id==task.survey_id)\
                        .filter(Video.downloaded!=False)\
                        .distinct().subquery()

        db.session.execute(
            update(Video)
            .where(Video.id.in_(select(video_sq.c.id)))
            .values({'downloaded': False}),
            execution_options={
                'synchronize_session': False
            }
        )

        db.session.commit()

        if then_set:
            setDownloadStatus.delay(task_id=task_id,labels=labels,include_empties=include_empties, include_video=include_video, include_frames=include_frames)
        else:
            GLOBALS.redisClient.delete(str(task.id)+'_filesToDownload')
            task.status = 'Ready'
            db.session.commit()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

@celery.task(bind=True,max_retries=5,ignore_result=True)
def setDownloadStatus(self,task_id,labels,include_empties, include_video, include_frames):
    '''Sets the download status of images for a particular task to let the fileHandler know what images to serve the client.'''

    try:
        task = db.session.query(Task).get(task_id)
        task.status='Preparing Download'
        db.session.commit()

        if ('0' in labels) or (labels==[]):
            labels = [r.id for r in task.labels]
            labels.append(GLOBALS.vhl_id)
            labels.append(GLOBALS.knocked_id)
            labels.append(GLOBALS.unknown_id)
        labels = [int(r) for r in labels]

        if include_frames:
            wantedImages = db.session.query(Image.id)\
                            .join(Detection)\
                            .join(Labelgroup)\
                            .outerjoin(Label,Labelgroup.labels)\
                            .filter(Labelgroup.task_id==task_id)    
        else:
            wantedImages = db.session.query(Image.id)\
                            .join(Camera)\
                            .outerjoin(Video)\
                            .join(Detection)\
                            .join(Labelgroup)\
                            .outerjoin(Label,Labelgroup.labels)\
                            .filter(Labelgroup.task_id==task_id)\
                            .filter(Video.id==None)
                            

        if include_video:
            wantedVideos = db.session.query(Video.id)\
                            .join(Camera)\
                            .join(Image)\
                            .join(Detection)\
                            .join(Labelgroup)\
                            .outerjoin(Label,Labelgroup.labels)\
                            .filter(Labelgroup.task_id==task_id)               
        
        if include_empties:
            if GLOBALS.nothing_id not in labels: labels.append(GLOBALS.nothing_id)

            # Include non-desired labelled images without detections
            rDetImages = rDets(db.session.query(Image.id.label('image_id'))\
                            .join(Detection)\
                            .join(Camera)\
                            .join(Trapgroup)\
                            .filter(Trapgroup.survey==task.survey))\
                            .subquery()
            
            wantedImages = wantedImages.outerjoin(rDetImages,rDetImages.c.image_id==Image.id)\
                            .filter(or_(\
                                Label.id.in_(labels),\
                                ~Labelgroup.labels.any(),\
                                rDetImages.c.image_id==None
                            ))

            if include_video:
                wantedVideos = wantedVideos.outerjoin(rDetImages,rDetImages.c.image_id==Image.id)\
                            .filter(or_(\
                                Label.id.in_(labels),\
                                ~Labelgroup.labels.any(),\
                                rDetImages.c.image_id==None
                            ))\
                            .filter(Image.zip_id==None) # NOTE: WE DO NOT KEEP EMPTY VIDEOS ANYMORE IN S3 (CAN"T BE DOWNLOADED)
        else:
            wantedImages = rDets(wantedImages.filter(Label.id.in_(labels)))
            if include_video:
                wantedVideos = rDets(wantedVideos.filter(Label.id.in_(labels)))

        wantedImages = wantedImages.distinct().subquery()

        unwantedImages = db.session.query(Image.id)\
                            .join(Camera)\
                            .join(Trapgroup)\
                            .filter(Trapgroup.survey_id==task.survey_id)\
                            .filter(Image.id.notin_(select(wantedImages.c.id)))\
                            .distinct().subquery()
        image_count = db.session.query(func.count(wantedImages.c.id)).scalar()  
        if not image_count: image_count = 0
        
        unwantedVideos = db.session.query(Video.id)\
                            .join(Camera)\
                            .join(Image)\
                            .join(Trapgroup)\
                            .filter(Trapgroup.survey_id==task.survey_id)
        if include_video:
            wantedVideos = wantedVideos.distinct().subquery()
            video_count = db.session.query(func.count(wantedVideos.c.id)).scalar()
            if not video_count: video_count = 0
            unwantedVideos = unwantedVideos.filter(Video.id.notin_(select(wantedVideos.c.id))).distinct().subquery()
        else:
            wantedVideos = None
            unwantedVideos = unwantedVideos.distinct().subquery()
            video_count = 0

        # Update download status
        db.session.execute(
            update(Image)
            .where(Image.id.in_(select(unwantedImages.c.id)))
            .values({'downloaded': True}),
            execution_options={
                'synchronize_session': False
            }
        )

        db.session.execute(
            update(Video)
            .where(Video.id.in_(select(unwantedVideos.c.id)))
            .values({'downloaded': True}),
            execution_options={
                'synchronize_session': False
            }
        )
        
        db.session.commit()

        # Get total count
        filesToDownload = image_count + video_count
        if Config.DEBUGGING: app.logger.info('Files to download: '+str(filesToDownload))
        GLOBALS.redisClient.set(str(task.id)+'_filesToDownload',filesToDownload)

        task = db.session.query(Task).get(task_id)
        task.status = 'Ready'
        db.session.commit()

        test=db.session.query(Image).join(Camera).join(Trapgroup).filter(Trapgroup.survey==task.survey).filter(Image.downloaded==False).distinct().count()
        testVideo=db.session.query(Video).join(Camera).join(Image).join(Trapgroup).filter(Trapgroup.survey==task.survey).filter(Video.downloaded==False).distinct().count()
        
        if test==0 and testVideo==0:
            resetDownloadStatus(task_id)

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

def checkUploadUser(user_id,survey_id):
    '''Checks if the upload is checked out by the specified user. If the survey is available, then the upload is checked out.'''
    
    upload_user = GLOBALS.redisClient.get('upload_user_'+str(survey_id))
    
    if upload_user==None:
        GLOBALS.redisClient.set('upload_user_'+str(survey_id),user_id)
        GLOBALS.redisClient.set('upload_ping_'+str(survey_id),datetime.utcnow().timestamp())
        return True
    else:   
        if int(upload_user.decode())==user_id:
            GLOBALS.redisClient.set('upload_ping_'+str(survey_id),datetime.utcnow().timestamp())
            return True
    
    return False

def update_staticgroups(survey_id,staticgroups,user_id,query_limit=20000):
    '''Updates the staticgroups and static detections for the specified survey.'''

    survey = db.session.query(Survey).get(survey_id)
    survey.status = 'Processing'
    db.session.commit()

    # Update staticgroups
    for staticgroup in staticgroups:
        if staticgroup['status'] in ['accepted','rejected']:
            static_group = db.session.query(Staticgroup).get(staticgroup['id'])
            static_group.status = staticgroup['status']
            static_group.user_id = user_id


    # Update detections
    while True:
        static_detections = db.session.query(Detection)\
                                    .join(Image)\
                                    .join(Camera)\
                                    .join(Trapgroup)\
                                    .join(Staticgroup)\
                                    .filter(Trapgroup.survey_id==survey_id)\
                                    .filter(or_(Staticgroup.status=='accepted',Staticgroup.status=='unknown'))\
                                    .filter(Detection.static!=True)\
                                    .distinct().limit(query_limit).all()
        
        if not static_detections: break

        images = []
        for detection in static_detections:
            images.append(detection.image)
            detection.static = True
        db.session.commit()

        for image in images:
            image.detection_rating = detection_rating(image)
        db.session.commit()

    while True:
        rejected_detections = db.session.query(Detection)\
                                    .join(Image)\
                                    .join(Camera)\
                                    .join(Trapgroup)\
                                    .join(Staticgroup)\
                                    .filter(Trapgroup.survey_id==survey_id)\
                                    .filter(Staticgroup.status=='rejected')\
                                    .filter(Detection.static!=False)\
                                    .distinct().limit(query_limit).all()
        
        if not rejected_detections: break

        images = []
        for detection in rejected_detections:
            images.append(detection.image)
            detection.static = False
        db.session.commit()

        for image in images:
            image.detection_rating = detection_rating(image)
        db.session.commit()

    return True


def verify_label(description,hotkey,parent):
    '''Verifies the label description and hotkey.'''	

    valid = True
    if description.lower() in ['knocked down','nothing','vehicles/humans/livestock','unknown','skip','remove false detections', 'mask area']:
        valid = False

    if not hotkey.isdigit() and not hotkey.isalpha() and not hotkey.isspace():
        valid = False

    if parent == 'None' or parent == 'none':
        parent = None

    if not parent:
        if hotkey.lower() in ['v', 'q', 'n', 'u']:
            valid = False
    else:
        if hotkey == '9':
            valid = False

    if hotkey == '0':
        valid = False

    if len(description) == 0 or len(hotkey) == 0:
        valid = False

    return valid

def getParentLabels(task_id,description,parent_labels,addLabel=True):
    '''Returns all a child label's parent labels.'''

    label = db.session.query(Label).filter(Label.description==description).filter(Label.task_id==task_id).first()
    if label:
        if addLabel: parent_labels.append(label.id)
        if label.parent:
            getParentLabels(task_id,label.parent.description,parent_labels)

    return parent_labels

def generate_api_key(survey_id=None):
    '''Generates a API key for Live Data integration'''
    if survey_id:
        idx = random.randint(0,24)
        survey_str = hashlib.md5(str(survey_id).encode()).hexdigest()[idx:idx+random.randint(2,8)]
        api_key = ''.join(secrets.choice(string.ascii_letters + string.digits) for i in range(32-len(survey_str))) + survey_str
    else:
        api_key = ''.join(secrets.choice(string.ascii_letters + string.digits) for i in range(32))
    hashed_key = hashlib.md5(api_key.encode()).hexdigest()
    while db.session.query(APIKey).filter(APIKey.api_key==hashed_key).first():
        api_key = ''.join(random.choices(string.ascii_letters + string.digits, k=32))
        hashed_key = hashlib.md5(api_key.encode()).hexdigest()
    return {'api_key':api_key,'hashed_key':hashed_key}

def generate_site_name(survey_id):
    '''Generates a unique site name for a new site'''
    site_count = db.session.query(Trapgroup).filter(Trapgroup.survey_id==survey_id).filter(Trapgroup.tag.like('Site%')).count()
    site_name = 'Site' + str(site_count+1)
    check = db.session.query(Trapgroup).filter(Trapgroup.survey_id==survey_id).filter(Trapgroup.tag==site_name).first()
    while check:
        site_count += 1
        site_name = 'Site' + str(site_count+1)
        check = db.session.query(Trapgroup).filter(Trapgroup.survey_id==survey_id).filter(Trapgroup.tag==site_name).first()
    return site_name

def generate_hotkey(species, task_id=None):
    '''Generates a unique hotkey for a new label.'''
    hotkey = None
    species = species.lower()
    invalid_hotkeys = ['0','9','v','q','n','u']
    if task_id:
        taken_hotkeys = [r[0] for r in db.session.query(Label.hotkey).filter(Label.task_id==task_id).all()]
    else:
        taken_hotkeys = []
    available_hotkeys = [c for c in (string.digits + string.ascii_lowercase) if c not in taken_hotkeys and c not in invalid_hotkeys]

    if len(available_hotkeys) > 0:
        if species[0] in available_hotkeys:
            hotkey = species[0]
        else:
            hotkey = available_hotkeys[0]

    return hotkey

@celery.task(bind=True,max_retries=2,ignore_result=True)
def cleanup_empty_restored_images(self,task_id):
    ''' Deletes empty images that have been restored from the zip files. '''

    try:

        cluster_sq = db.session.query(Cluster.id)\
                        .join(Image, Cluster.images)\
                        .join(Detection)\
                        .filter(Cluster.task_id==task_id)\
                        .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                        .distinct().subquery()             


        image_data = db.session.query(Image.id, Image.filename, Camera.path)\
                            .join(Camera, Image.camera_id==Camera.id)\
                            .join(Cluster, Image.clusters)\
                            .outerjoin(cluster_sq, cluster_sq.c.id==Cluster.id)\
                            .filter(Cluster.task_id==task_id)\
                            .filter(cluster_sq.c.id==None)\
                            .filter(Image.zip_id!=None)\
                            .distinct().all()

        for image in image_data:
            image_path = image[2] + '/' + image[1]
            splits = image_path.split('/')
            splits[0] = splits[0] + '-comp'
            image_key = '/'.join(splits)
            try:
                GLOBALS.s3client.delete_object(Bucket=Config.BUCKET, Key=image_key)
            except:
                pass


    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True 

@celery.task(bind=True,max_retries=5,ignore_result=True)
def deleteFile(self,fileName):
    '''
    Celery task that periodically checks for and attempts to delete specified file on S3. Used to cleanup files after successful download.

        Parameters:
            filename (str): The path of the file to be deleted
    '''
    
    # try:
    #     if os.path.isfile(fileName):
    #         try:
    #             os.remove(fileName)
    #         except:
    #             deleteFile.apply_async(kwargs={'fileName': fileName}, countdown=300, queue='short')

    # except Exception as exc:
    #     app.logger.info(' ')
    #     app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
    #     app.logger.info(traceback.format_exc())
    #     app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
    #     app.logger.info(' ')
    #     self.retry(exc=exc, countdown= retryTime(self.request.retries))

    try:
        GLOBALS.s3client.delete_object(Bucket=Config.BUCKET, Key=fileName)
    except:
        pass

    finally:
        db.session.remove()

    return True

def calculate_restore_expiry_date(restore_date,restore_time,days):
    '''Calculates the expiry date for objects in Glacier DEEP ARCHIVE after a restore request.'''
    
    expiry_date = None
    try:
        available_date = restore_date + timedelta(seconds=restore_time)
        # if the available date and restore date is on the same day we need to add an extra day
        if available_date.date() == restore_date.date():
            expiry_date = available_date + timedelta(days=days+1)
        else:
            expiry_date = available_date + timedelta(days=days)
        expiry_date = expiry_date.replace(hour=0,minute=0,second=0,microsecond=0)
    except:
        expiry_date = None

    return expiry_date

def reconcile_cluster_labelgroup_labels_and_tags(task_id):
    '''
    During annotation we simply set the cluster labels and tags for speed. If a cluster is huge, then the request runs the risk of timing out while the labelgroup
    labels and tags are updated for all the detections. So we reconcile them at wrap up here instead.
    '''
    
    # Reconcile Labels first
    labels = [r[0] for r in db.session.query(Label.id).filter(Label.task_id==task_id).distinct().all()]
    global_label_ids = [GLOBALS.vhl_id,GLOBALS.nothing_id,GLOBALS.unknown_id,GLOBALS.knocked_id]
    labels.extend(global_label_ids)

    # Add labels to labelgroups that are in cluster
    for label_id in labels:

        while True:
            labelgroups = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .join(labelstable,labelstable.c.cluster_id==Cluster.id)\
                                .outerjoin(detectionLabels, and_(
                                    detectionLabels.c.labelgroup_id==Labelgroup.id,
                                    detectionLabels.c.label_id==label_id
                                ))\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(labelstable.c.label_id==label_id)\
                                .filter(detectionLabels.c.label_id==None)\
                                .filter(Labelgroup.checked==False)\
                                .distinct().limit(10000).all()]
            
            if not labelgroups: break

            if label_id in global_label_ids:
                for chunk in chunker(labelgroups,200):
                    insert_values = []
                    for labelgroup_id in chunk:
                        insert_values.append({
                            'labelgroup_id': labelgroup_id,
                            'label_id': label_id
                        })
                        
                    if insert_values: db.session.execute(insert(detectionLabels), insert_values)
                    db.session.commit()
            else:
                insert_values = []
                for labelgroup_id in labelgroups:
                    insert_values.append({
                        'labelgroup_id': labelgroup_id,
                        'label_id': label_id
                    })
                    
                if insert_values: db.session.execute(insert(detectionLabels), insert_values)
                db.session.commit()

    # Remove labels from labelgroups that are not in cluster
    for label_id in labels:

        while True:
            labelgroups = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .join(detectionLabels,detectionLabels.c.labelgroup_id==Labelgroup.id)\
                                .outerjoin(labelstable,and_(
                                    labelstable.c.cluster_id==Cluster.id,
                                    labelstable.c.label_id==label_id
                                ))\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(detectionLabels.c.label_id==label_id)\
                                .filter(labelstable.c.label_id==None)\
                                .filter(Labelgroup.checked==False)\
                                .distinct().limit(10000).all()]
            
            if not labelgroups: break
            
            for chunk in chunker(labelgroups,1000):
                db.session.query(detectionLabels).filter(detectionLabels.c.labelgroup_id.in_(chunk)).filter(detectionLabels.c.label_id==label_id).delete(synchronize_session=False)
                if label_id in global_label_ids: db.session.commit()

            db.session.commit()

    # Then reconcile tags
    task_tags = [r[0] for r in db.session.query(Tag.id).filter(Tag.task_id==task_id).distinct().all()]

    # Add tags to labelgroups that are in cluster
    for tag_id in task_tags:

        while True:
            labelgroups = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .join(tags,tags.c.cluster_id==Cluster.id)\
                                .outerjoin(detectionTags,and_(
                                        detectionTags.c.labelgroup_id==Labelgroup.id,
                                        detectionTags.c.tag_id==tag_id
                                ))\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(tags.c.tag_id==tag_id)\
                                .filter(detectionTags.c.tag_id==None)\
                                .distinct().limit(10000).all()]
                                # .filter(Labelgroup.checked==False)\
            
            if not labelgroups: break
            
            insert_values = []
            for labelgroup_id in labelgroups:
                insert_values.append({
                    'labelgroup_id': labelgroup_id,
                    'tag_id': tag_id
                })
            if insert_values: db.session.execute(insert(detectionTags), insert_values)

            db.session.commit()

    # Remove tags from labelgroups that are not in cluster
    for tag_id in task_tags:

        while True:
            labelgroups = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .join(detectionTags,detectionTags.c.labelgroup_id==Labelgroup.id)\
                                .outerjoin(tags,and_(
                                    tags.c.cluster_id==Cluster.id,
                                    tags.c.tag_id==tag_id
                                ))\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(detectionTags.c.tag_id==tag_id)\
                                .filter(tags.c.tag_id==None)\
                                .distinct().limit(10000).all()]
                                # .filter(Labelgroup.checked==False)\
            
            if not labelgroups: break
            
            for chunk in chunker(labelgroups,1000):
                db.session.query(detectionTags).filter(detectionTags.c.labelgroup_id.in_(chunk)).filter(detectionTags.c.tag_id==tag_id).delete(synchronize_session=False)

            db.session.commit()

    return True

@celery.task(bind=True,max_retries=2,ignore_result=True)
def update_labelgroup_labels_tags(self,cluster_id):
    ''' Updates the labelgroup labels and tags for a given cluster. '''

    try:

        cluster = db.session.query(Cluster).get(cluster_id)
        cluster_label_ids = [lab.id for lab in cluster.labels]
        cluster_tag_ids = [tag.id for tag in cluster.tags]
        global_label_ids = [GLOBALS.vhl_id,GLOBALS.nothing_id,GLOBALS.unknown_id,GLOBALS.knocked_id]
        # Update labels
        for label_id in cluster_label_ids:
            while True:
                labelgroups = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .filter(Cluster.id==cluster_id)\
                                .filter(Labelgroup.task_id==cluster.task_id)\
                                .outerjoin(detectionLabels, and_(
                                    detectionLabels.c.labelgroup_id==Labelgroup.id,
                                    detectionLabels.c.label_id==label_id
                                ))\
                                .filter(detectionLabels.c.label_id==None)\
                                .distinct().limit(10000).all()]
                
                if not labelgroups: break

                if label_id in global_label_ids:
                    chunk_size = 200
                else:
                    chunk_size = 1000

                for chunk in chunker(labelgroups,chunk_size):
                    insert_values = []
                    for labelgroup_id in chunk:
                        insert_values.append({
                            'labelgroup_id': labelgroup_id,
                            'label_id': label_id
                        })
                    if insert_values: db.session.execute(insert(detectionLabels), insert_values)
                    db.session.query(Labelgroup).filter(Labelgroup.id.in_(chunk)).update({'checked': False}, synchronize_session=False)
                    db.session.commit()

        labels = [r[0] for r in db.session.query(Label.id).filter(Label.task_id==cluster.task_id).distinct().all()]
        labels.extend(global_label_ids)
        labels = [r for r in labels if r not in cluster_label_ids]

        # Remove labels
        for label_id in labels:
            while True:
                labelgroups = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .filter(Cluster.id==cluster_id)\
                                .filter(Labelgroup.task_id==cluster.task_id)\
                                .join(detectionLabels,detectionLabels.c.labelgroup_id==Labelgroup.id)\
                                .outerjoin(labelstable,and_(
                                    labelstable.c.cluster_id==Cluster.id,
                                    labelstable.c.label_id==label_id
                                ))\
                                .filter(detectionLabels.c.label_id==label_id)\
                                .filter(labelstable.c.label_id==None)\
                                .distinct().limit(10000).all()]
                
                if not labelgroups: break
                
                for chunk in chunker(labelgroups,1000):
                    db.session.query(detectionLabels).filter(detectionLabels.c.labelgroup_id.in_(chunk)).filter(detectionLabels.c.label_id==label_id).delete(synchronize_session=False)
                    db.session.query(Labelgroup).filter(Labelgroup.id.in_(chunk)).update({'checked': False}, synchronize_session=False)
                    db.session.commit()

        # Update tags
        for tag_id in cluster_tag_ids:
            while True:
                labelgroups = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .filter(Cluster.id==cluster_id)\
                                .filter(Labelgroup.task_id==cluster.task_id)\
                                .outerjoin(detectionTags, and_(
                                    detectionTags.c.labelgroup_id==Labelgroup.id,
                                    detectionTags.c.tag_id==tag_id
                                ))\
                                .filter(detectionTags.c.tag_id==None)\
                                .distinct().limit(10000).all()]
                
                if not labelgroups: break
                
                for chunk in chunker(labelgroups,1000):
                    insert_values = []
                    for labelgroup_id in chunk:
                        insert_values.append({
                            'labelgroup_id': labelgroup_id,
                            'tag_id': tag_id
                        })
                    if insert_values: db.session.execute(insert(detectionTags), insert_values)

                    db.session.commit()

        tag_ids = [r[0] for r in db.session.query(Tag.id).filter(Tag.task_id==cluster.task_id).distinct().all()]
        tag_ids = [r for r in tag_ids if r not in cluster_tag_ids]
        
        # Remove tags
        for tag_id in tag_ids:
            while True:
                labelgroups = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .filter(Cluster.id==cluster_id)\
                                .filter(Labelgroup.task_id==cluster.task_id)\
                                .join(detectionTags,detectionTags.c.labelgroup_id==Labelgroup.id)\
                                .outerjoin(tags,and_(
                                    tags.c.cluster_id==Cluster.id,
                                    tags.c.tag_id==tag_id
                                ))\
                                .filter(detectionTags.c.tag_id==tag_id)\
                                .filter(tags.c.tag_id==None)\
                                .distinct().limit(10000).all()]
                
                if not labelgroups: break
                
                for chunk in chunker(labelgroups,1000):
                    db.session.query(detectionTags).filter(detectionTags.c.labelgroup_id.in_(chunk)).filter(detectionTags.c.tag_id==tag_id).delete(synchronize_session=False)
                    db.session.commit()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True 

def hideSmallDetections(survey_id,ignore_small_detections,edge,query_limit=20000):
    ''' Sets all small detections to hidden for a survey.'''

    survey = db.session.query(Survey).get(survey_id)
    if survey.status in Config.SURVEY_READY_STATUSES:
        survey.status = 'Processing'
        db.session.commit()

    while True:
        # Don't edit the Detection.status != 'deleted' line
        detections = db.session.query(Detection)\
                                .join(Image) \
                                .join(Camera) \
                                .join(Trapgroup) \
                                .filter(Trapgroup.survey_id==survey_id) \
                                .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                                .filter(Detection.static == False) \
                                .filter(~Detection.status.in_(['deleted','masked'])) \
                                .filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) < Config.SMALL_DET_AREA)

        if (not edge) and (ignore_small_detections==False) and (survey.sky_masked==True):
            detections = detections.filter(Detection.bottom>=Config.SKY_CONST)
        
        if ignore_small_detections==True:
            status = 'hidden'
        else:
            status = 'active'

        detections = detections.filter(Detection.status!=status).distinct().limit(query_limit).all()

        if not detections: break
                                
        # for chunk in chunker(detections,1000):
        for detection in detections:
            detection.status = status
        db.session.commit()

    survey = db.session.query(Survey).get(survey_id)
    if ignore_small_detections==True:
        survey.ignore_small_detections = True
    else:
        survey.ignore_small_detections = False
    db.session.commit()

    return True

def maskSky(survey_id,sky_masked,edge,query_limit=20000):
    ''' Masks all detections in the sky for a survey.'''

    survey = db.session.query(Survey).get(survey_id)
    if survey.status in Config.SURVEY_READY_STATUSES:
        survey.status = 'Processing'
        db.session.commit()

    while True:
        # Don't edit the Detection.status != 'deleted' line
        detections = db.session.query(Detection)\
                                .join(Image) \
                                .join(Camera) \
                                .join(Trapgroup) \
                                .filter(Trapgroup.survey_id==survey_id) \
                                .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                                .filter(Detection.static == False) \
                                .filter(~Detection.status.in_(['deleted','masked'])) \
                                .filter(Detection.bottom<Config.SKY_CONST)


        if (not edge) and (sky_masked==False) and (survey.ignore_small_detections==True):
            detections = detections.filter(((Detection.right-Detection.left)*(Detection.bottom-Detection.top)) > Config.SMALL_DET_AREA)
                                
        if sky_masked==True:
            status = 'hidden'
        else:
            status = 'active'

        detections = detections.filter(Detection.status!=status).distinct().limit(query_limit).all()

        if not detections: break
                                
        # for chunk in chunker(detections,1000):
        for detection in detections:
            detection.status = status
        db.session.commit()

    survey = db.session.query(Survey).get(survey_id)
    if sky_masked==True:
        survey.sky_masked = True
    else:
        survey.sky_masked = False

    db.session.commit()

    return True

def get_utc_offset(lat,lon):
    '''Returns a timedelta object for the current time zone of a given set of coordinates'''
    try:
        tf = timezonefinder.TimezoneFinder()
        timezone_str = tf.timezone_at(lat=lat, lng=lon)
        tz = pytz.timezone(timezone_str)
        offset = datetime.utcnow().astimezone(tz).utcoffset()
    except:
        offset = timedelta(hours=0)
    return offset

def checkChildTranslations(label):
    '''Check if any children of a label already has a translation.'''
    
    result = False
    labelChildren = db.session.query(Label).filter(Label.parent==label).filter(Label.task==label.task).all()
    for child in labelChildren:
        check = db.session.query(Translation)\
                        .filter(Translation.label_id==child.id)\
                        .first()

        if check:
            result = True
            break
        else:
            result = checkChildTranslations(child)
            if result:
                break
    
    return result

def createChildTranslations(classification,task_id,label):
    '''Creates a translation object in the database for the specified label and task, along with all its children.'''

    # translation = db.session.query(Translation)\
    #                                 .filter(Translation.task_id==task_id)\
    #                                 .filter(Translation.label_id==label.id)\
    #                                 .filter(Translation.classification==classification)\
    #                                 .first()

    # if translation == None:
    translation = Translation(classification=classification, label_id=label.id, task_id=task_id)
    db.session.add(translation)

    labelChildren = db.session.query(Label).filter(Label.parent==label).filter(Label.task_id==task_id).all()
    for child in labelChildren:
        createChildTranslations(classification,task_id,child)
    return True

def cluster_timestampless(task_id,trapgroup_id,starting_last_cluster_id,query_limit):
    '''
        Clusters the timestampless images for the specified task and trapgroup.
        -Videos are handled by creating video-based clusters
        -Images are handled by creating single-image clusters
    '''

    # This is a utility SQ for finding the irrelevant images:
    # knock downs
    downLabel = db.session.query(Label).get(GLOBALS.knocked_id)
    irrelevantImagesSQ = db.session.query(Image.id.label('image_id'),Labelgroup.id.label('labelgroup_id'))\
                        .join(Detection,Detection.image_id==Image.id)\
                        .join(Labelgroup)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Labelgroup.labels.contains(downLabel))\
                        .subquery()

    # This fetches the associated Earth Ranger IDs for each cluster
    ERIDSQ = db.session.query(
                            Cluster.id.label('cluster_id'),
                            func.group_concat(ERangerID.id).label('er_ids')
                        )\
                        .join(ERangerID)\
                        .filter(Cluster.task_id==task_id)\
                        .group_by(Cluster.id)\
                        .subquery()

    # Prepare cluster info for each image that needs to be copied across
    clusterInfoSQ = db.session.query(
                            Image.id.label('image_id'),
                            Cluster.notes,
                            Cluster.user_id,
                            Cluster.timestamp,
                            Cluster.checked,
                            Cluster.id.label('cluster_id'),
                            ERIDSQ.c.er_ids,
                            func.row_number().over(
                                partition_by=Image.id,
                                order_by=Cluster.id
                            ).label('row_number')
                        )\
                        .join(Cluster, Image.clusters)\
                        .outerjoin(ERIDSQ, ERIDSQ.c.cluster_id==Cluster.id)\
                        .filter(Cluster.task_id == task_id)\
                        .subquery()

    imageSQ = db.session.query(
                                Image.id.label('image_id'),
                                func.row_number().over(order_by=[Video.id,Image.id]).label("row_number")
                            )\
                            .outerjoin(irrelevantImagesSQ,irrelevantImagesSQ.c.image_id==Image.id)\
                            .join(Camera)\
                            .outerjoin(Video)\
                            .filter(Camera.trapgroup_id==trapgroup_id)\
                            .filter(Image.corrected_timestamp==None)\
                            .filter(irrelevantImagesSQ.c.labelgroup_id==None)\
                            .order_by(Video.id,Image.id)\
                            .subquery()
    
    current_row = 0
    final_row = db.session.query(imageSQ.c.row_number).order_by(desc(imageSQ.c.row_number)).first()
    final_row = final_row[0] if final_row else 0
    while current_row!=final_row:
        imageData = db.session.query(
                                Image,
                                Video.id,
                                clusterInfoSQ.c.notes,
                                clusterInfoSQ.c.user_id,
                                clusterInfoSQ.c.timestamp,
                                clusterInfoSQ.c.checked,
                                clusterInfoSQ.c.er_ids,
                                imageSQ.c.row_number
                            )\
                            .join(imageSQ,imageSQ.c.image_id==Image.id)\
                            .outerjoin(clusterInfoSQ,clusterInfoSQ.c.image_id==Image.id)\
                            .join(Camera)\
                            .outerjoin(Video)\
                            .filter(imageSQ.c.row_number>current_row)\
                            .filter(or_(clusterInfoSQ.c.row_number==1,clusterInfoSQ.c.row_number==None))\
                            .order_by(imageSQ.c.row_number)\
                            .distinct().limit(query_limit).all()
        
        if not imageData: break

        last_video_id = imageData[-1][1]
        max_query = True if (len(imageData) == query_limit) else False
        single_cluster = True if (imageData[0][1] == imageData[-1][1]) else False
        admin = db.session.query(User).filter(User.username=='Admin').first()

        clusters = []
        images = []
        current_video = None
        for image, video_id, notes, user_id, timestamp, checked, er_ids, row_number in imageData:

            if er_ids: er_ids = [er_id for er_id in er_ids.split(',')]

            if (video_id!=current_video) or (current_video is None):
                # new video encountered - create previous cluster

                # This avoids a possible video split across a max_query scenario
                if max_query and not single_cluster and (video_id==last_video_id) and (video_id is not None): break

                if images:
                    if cluster_checked==None: cluster_checked = False
                    cluster = Cluster(
                                    task_id=task_id,
                                    notes=cluster_notes,
                                    user_id=cluster_user_id,
                                    timestamp=cluster_timestamp,
                                    checked=cluster_checked,
                                    examined=True
                                )
                    cluster.images = images
                    if cluster_er_ids: cluster.earth_ranger_ids = db.session.query(ERangerID).filter(ERangerID.id.in_(cluster_er_ids)).all()
                    clusters.append(cluster)
                
                images = []
                cluster_notes = None
                cluster_user_id = None
                cluster_timestamp = None
                cluster_checked = None
                cluster_er_ids = []
                current_video = video_id

            # AI labels are overwritten - so don't copy admin ID and timestamp
            if cluster_notes is None: cluster_notes = notes
            if (cluster_user_id is None) and (user_id!=admin.id): cluster_user_id = user_id
            if (cluster_timestamp is None) and (user_id!=admin.id): cluster_timestamp = timestamp
            if cluster_checked is None: cluster_checked = checked
            if er_ids: cluster_er_ids.extend(er_ids)
            images.append(image)
            current_row = row_number

        # save the last cluster
        if images:
            if cluster_checked==None: cluster_checked = False
            cluster = Cluster(
                            task_id=task_id,
                            notes=cluster_notes,
                            user_id=cluster_user_id,
                            timestamp=cluster_timestamp,
                            checked=cluster_checked,
                            examined=True
                        )
            cluster.images = images
            if cluster_er_ids: cluster.earth_ranger_ids = db.session.query(ERangerID).filter(ERangerID.id.in_(cluster_er_ids)).all()
            clusters.append(cluster)

        if clusters:
            db.session.add_all(clusters)
            db.session.commit()
    
    return True

def time_based_clustering(task_id,trapgroup_id,query_limit,timestamp=None):
    '''
        Performs traditional timestamp-based clustering for the specified task and trapgroup.
        -Images that are less than one minute apart are clustered together
        -For motion-triggered camera traps
        -Long clusters (>MAX_CLUSTER_MINUTES) are left unclustered
    '''

    # This sq finds the images that need to be processed
    # We always want to leave knocked-down images
    downLabel = db.session.query(Label).get(GLOBALS.knocked_id)
    irrelevantImagesSQ = db.session.query(Image.id.label('image_id'),Labelgroup.id.label('labelgroup_id'))\
                        .join(Detection,Detection.image_id==Image.id)\
                        .join(Labelgroup)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Labelgroup.labels.contains(downLabel))\
                        .subquery()
    
    # Here we get the current and previous timestamp for each image in the trapgroup
    imageSQ = db.session.query(
                            Image.id.label('id'),
                            Image.corrected_timestamp.label('timestamp'),
                            Image.filename.label('filename'),
                            func.lag(Image.corrected_timestamp).over(order_by=[Image.corrected_timestamp,Image.filename]).label("prev_timestamp")
                        )\
                        .outerjoin(irrelevantImagesSQ,irrelevantImagesSQ.c.image_id==Image.id)\
                        .join(Camera)\
                        .filter(Camera.trapgroup_id==trapgroup_id)\
                        .filter(Image.corrected_timestamp!=None)\
                        .filter(irrelevantImagesSQ.c.labelgroup_id==None)

    # This is for knockdown reclustering: we want to look at all images from the knock point onward.
    # Knocked images aren't reclustered by default
    if timestamp: imageSQ.filter(Image.corrected_timestamp>=timestamp)

    imageSQ = imageSQ.subquery()

    # Here we generate clusters based on time deltas of less than a minute
    clusterSQ = db.session.query(
                            imageSQ.c.id.label('id'),
                            func.row_number().over(order_by=[imageSQ.c.timestamp,imageSQ.c.filename]).label("row_number"),
                            func.sum(
                                case(
                                    (
                                        (imageSQ.c.prev_timestamp == None) |
                                        (func.timestampdiff(literal_column("SECOND"), imageSQ.c.prev_timestamp, imageSQ.c.timestamp) > 60),
                                        1
                                    ),
                                    else_=0
                                )
                            )
                            .over(order_by=[imageSQ.c.timestamp,imageSQ.c.filename]).label('cluster_number')
                        )\
                        .subquery()

    # This fetches the associated Earth Ranger IDs for each cluster
    ERIDSQ = db.session.query(
                            Cluster.id.label('cluster_id'),
                            func.group_concat(ERangerID.id).label('er_ids')
                        )\
                        .join(ERangerID)\
                        .filter(Cluster.task_id==task_id)\
                        .group_by(Cluster.id)\
                        .subquery()

    # here we get the old cluster info for each image
    clusterInfoSQ = db.session.query(
                            Image.id.label('image_id'),
                            Cluster.notes,
                            Cluster.user_id,
                            Cluster.timestamp,
                            Cluster.checked,
                            Cluster.id.label('cluster_id'),
                            ERIDSQ.c.er_ids,
                            func.row_number().over(
                                partition_by=Image.id,
                                order_by=Cluster.id
                            ).label('row_number')
                        )\
                        .join(Cluster, Image.clusters)\
                        .outerjoin(ERIDSQ, ERIDSQ.c.cluster_id==Cluster.id)\
                        .filter(Cluster.task_id == task_id)\
                        .subquery()

    admin = db.session.query(User).filter(User.username=='Admin').first()

    current_row = 0
    final_row = db.session.query(clusterSQ.c.row_number).order_by(desc(clusterSQ.c.row_number)).first()
    final_row = final_row[0] if final_row else 0
    while current_row!=final_row:
        # Here we fetch the next query_limit rows beyond our current position
        clusterQuery = db.session.query(
                                Image,
                                clusterSQ.c.cluster_number,
                                clusterSQ.c.row_number,
                                clusterInfoSQ.c.notes,
                                clusterInfoSQ.c.user_id,
                                clusterInfoSQ.c.timestamp,
                                clusterInfoSQ.c.checked,
                                clusterInfoSQ.c.er_ids
                            )\
                            .join(clusterSQ,clusterSQ.c.id==Image.id)\
                            .outerjoin(clusterInfoSQ,clusterInfoSQ.c.image_id==Image.id)\
                            .filter(or_(clusterInfoSQ.c.row_number==1,clusterInfoSQ.c.row_number==None))\
                            .filter(clusterSQ.c.row_number>current_row)\
                            .order_by(clusterSQ.c.row_number).limit(query_limit).all()

        if clusterQuery==[]: break

        single_cluster = True if (clusterQuery[0][1]==clusterQuery[-1][1]) else False
        max_query = True if (len(clusterQuery)==query_limit) else False
        last_cluster_number = clusterQuery[-1][1]

        clusters = []
        images = []
        cluster_notes = None
        cluster_user_id = None
        cluster_timestamp = None
        cluster_checked = None
        cluster_er_ids = []
        current_cluster_number = None
        for image, cluster_number, row_number, notes, user_id, timestamp, checked, er_ids in clusterQuery:

            if er_ids: er_ids = [er_id for er_id in er_ids.split(',')]

            # Check if a new cluster encountered
            if cluster_number!=current_cluster_number:
                # here we want to drop a potential incomplete cluster if the limit was reached
                # but we can't skip a single (>query_limit images) cluster otherwise we'll get stuck
                # this essentially will limit our maximum cluster size to the query_limit
                if max_query and not single_cluster and (cluster_number==last_cluster_number): break

                if images:
                    # wrap up previous cluster
                    if (images[-1].corrected_timestamp-images[0].corrected_timestamp).total_seconds() > Config.MAX_CLUSTER_MINUTES * 60:
                        # long cluster - leave these for the detection/presence clustering later on
                        pass
                    else:
                        # normal cluster
                        if cluster_checked==None: cluster_checked = False
                        cluster = Cluster(
                                        task_id=task_id,
                                        notes=cluster_notes,
                                        user_id=cluster_user_id,
                                        timestamp=cluster_timestamp,
                                        checked=cluster_checked,
                                        examined=True
                                    )
                        cluster.images = images
                        if cluster_er_ids: cluster.earth_ranger_ids = db.session.query(ERangerID).filter(ERangerID.id.in_(cluster_er_ids)).all()
                        clusters.append(cluster)

                # Start new cluster
                images = []
                cluster_notes = None
                cluster_user_id = None
                cluster_timestamp = None
                cluster_checked = None
                cluster_er_ids = []
                current_cluster_number = cluster_number

            # If clusters are being joined and one cluster has info but not the other, we are just going to keep the first non-null value
            # AI labels are overwritten - so don't copy admin ID and timestamp
            if cluster_notes is None: cluster_notes = notes
            if (cluster_user_id is None) and (user_id!=admin.id): cluster_user_id = user_id
            if (cluster_timestamp is None) and (user_id!=admin.id): cluster_timestamp = timestamp
            if cluster_checked is None: cluster_checked = checked
            if er_ids: cluster_er_ids.extend(er_ids)

            images.append(image)
            current_row = row_number

        # wrap up final cluster
        if images:
            if (images[-1].corrected_timestamp-images[0].corrected_timestamp).total_seconds() > Config.MAX_CLUSTER_MINUTES * 60:
                # long cluster - leave these for the detection/presence clustering later on
                pass
            else:
                # normal cluster
                if cluster_checked==None: cluster_checked = False
                cluster = Cluster(
                                task_id=task_id,
                                notes=cluster_notes,
                                user_id=cluster_user_id,
                                timestamp=cluster_timestamp,
                                checked=cluster_checked,
                                examined=True
                            )
                cluster.images = images
                if cluster_er_ids: cluster.earth_ranger_ids = db.session.query(ERangerID).filter(ERangerID.id.in_(cluster_er_ids)).all()
                clusters.append(cluster)

        db.session.add_all(clusters)
        db.session.commit()
    
    return True

def det_presence_clustering(task_id,trapgroup_id,starting_last_cluster_id,query_limit,timestamp=None):
    '''
        New detection presence/absence clustering for the specified task and trapgroup.
        -Groups images from the trapgroup based on presence/absence of detections across all the associated cameras.
        -Camera status reset after MAX_CLUSTER_MINUTES/2
        -long clusters are broken up at MAX_CLUSTER_MINUTES
        -For long clusters and time-triggered cameras
    '''

    # This is a utility SQ for finding the irrelevant images:
    # knock downs
    # already-clustered
    # before the specified timestamp (knock-down)
    downLabel = db.session.query(Label).get(GLOBALS.knocked_id)
    alreadyClusteredSQ = db.session.query(Image.id.label('image_id'),Cluster.id.label('cluster_id'))\
                        .join(Cluster,Image.clusters)\
                        .filter(Cluster.task_id==task_id)\
                        .filter(Cluster.id>starting_last_cluster_id)\
                        .subquery()
    
    knockedImagesSQ = db.session.query(Image.id.label('image_id'),Labelgroup.id.label('labelgroup_id'))\
                        .join(Detection,Detection.image_id==Image.id)\
                        .join(Labelgroup)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Labelgroup.labels.contains(downLabel))\
                        .subquery()

    # This finds all the relevent detections in the trapgroup
    rDetsSQ = rDets(db.session.query(Image.id.label('image_id'),func.count(Detection.id).label('count')).join(Detection).join(Camera).filter(Camera.trapgroup_id==trapgroup_id)).group_by(Image.id).subquery()

    # This generates a detection presence/absence field per image
    imageDetectionSQ = db.session.query(
                                    Image.id.label('image_id'),
                                    Image.filename.label('filename'),
                                    Image.corrected_timestamp.label('timestamp'),
                                    Camera.cameragroup_id.label('cameragroup_id'),
                                    Camera.trapgroup_id.label('trapgroup_id'),
                                    case(
                                        (
                                            (rDetsSQ.c.count==None) |
                                            (rDetsSQ.c.count==0),
                                            0
                                        ),
                                        else_=1
                                    ).label('det_presence')
                                )\
                                .outerjoin(alreadyClusteredSQ,alreadyClusteredSQ.c.image_id==Image.id)\
                                .outerjoin(knockedImagesSQ,knockedImagesSQ.c.image_id==Image.id)\
                                .join(Camera)\
                                .outerjoin(rDetsSQ,rDetsSQ.c.image_id==Image.id)\
                                .filter(Camera.trapgroup_id==trapgroup_id)\
                                .filter(Image.corrected_timestamp!=None)\
                                .filter(alreadyClusteredSQ.c.cluster_id==None)\
                                .filter(knockedImagesSQ.c.labelgroup_id==None)
    
    if timestamp: imageDetectionSQ = imageDetectionSQ.filter(Image.corrected_timestamp>=timestamp)

    imageDetectionSQ = imageDetectionSQ.group_by(Image.id).subquery()

    # This then creates a lagged version of the det presence and timestamps to help find deltas later on
    prevPresenceSQ = db.session.query(
                                    imageDetectionSQ.c.image_id.label('image_id'),
                                    imageDetectionSQ.c.filename.label('filename'),
                                    imageDetectionSQ.c.cameragroup_id.label('cameragroup_id'),
                                    imageDetectionSQ.c.trapgroup_id.label('trapgroup_id'),
                                    imageDetectionSQ.c.det_presence.label('det_presence'),
                                    imageDetectionSQ.c.timestamp.label('timestamp'),
                                    func.lag(imageDetectionSQ.c.det_presence).over(partition_by=imageDetectionSQ.c.cameragroup_id,order_by=[imageDetectionSQ.c.timestamp,imageDetectionSQ.c.filename]).label("prev_presence"),
                                    func.lag(imageDetectionSQ.c.timestamp).over(partition_by=imageDetectionSQ.c.cameragroup_id,order_by=[imageDetectionSQ.c.timestamp,imageDetectionSQ.c.filename]).label("prev_timestamp")
                                )\
                                .subquery()

    # Here we can now generate per-cameragroup clusters based on deltas in detection presence/absence up to a maximum cluster time
    cameraClusterSQ = db.session.query(
                                    prevPresenceSQ.c.image_id.label('image_id'),
                                    prevPresenceSQ.c.filename.label('filename'),
                                    prevPresenceSQ.c.cameragroup_id.label('cameragroup_id'),
                                    prevPresenceSQ.c.trapgroup_id.label('trapgroup_id'),
                                    prevPresenceSQ.c.det_presence.label('det_presence'),
                                    prevPresenceSQ.c.timestamp.label('timestamp'),
                                    func.sum(
                                        case(
                                            (
                                                (prevPresenceSQ.c.prev_presence == None) |
                                                (prevPresenceSQ.c.det_presence!=prevPresenceSQ.c.prev_presence) |
                                                (func.timestampdiff(literal_column("SECOND"), prevPresenceSQ.c.prev_timestamp, prevPresenceSQ.c.timestamp) > (Config.MAX_CLUSTER_MINUTES*60/2)),
                                                1
                                            ),
                                            else_=0
                                        )
                                    )
                                    .over(partition_by=prevPresenceSQ.c.cameragroup_id,order_by=[prevPresenceSQ.c.timestamp,prevPresenceSQ.c.filename]).label('cluster_number')
                                )\
                                .subquery()
    
    # This fetches the associated Earth Ranger IDs for each cluster
    ERIDSQ = db.session.query(
                            Cluster.id.label('cluster_id'),
                            func.group_concat(ERangerID.id).label('er_ids')
                        )\
                        .join(ERangerID)\
                        .filter(Cluster.task_id==task_id)\
                        .group_by(Cluster.id)\
                        .subquery()

    # # Here we pull the cluster info from the old clusters that are being replaced
    clusterInfoSQ = db.session.query(
                            Image.id.label('image_id'),
                            Cluster.notes,
                            Cluster.user_id,
                            Cluster.timestamp,
                            Cluster.checked,
                            Cluster.id.label('cluster_id'),
                            ERIDSQ.c.er_ids,
                            func.row_number().over(
                                partition_by=Image.id,
                                order_by=Cluster.id
                            ).label('row_number')
                        )\
                        .join(Cluster, Image.clusters)\
                        .outerjoin(ERIDSQ, ERIDSQ.c.cluster_id==Cluster.id)\
                        .filter(Cluster.task_id == task_id)\
                        .subquery()

    # Here we can now can actually query the clusters themselves along with all the fields we need
    cameragroupClusters = db.session.query(
                                    cameraClusterSQ.c.cameragroup_id.label('cameragroup_id'),
                                    cameraClusterSQ.c.det_presence.label('det_presence'),
                                    func.min(cameraClusterSQ.c.timestamp).label('start'),
                                    func.max(cameraClusterSQ.c.timestamp).label('end'),
                                    func.group_concat(Image.id).label('image_ids'),
                                    func.row_number().over(order_by=[cameraClusterSQ.c.timestamp,cameraClusterSQ.c.filename]).label("row_number")
                                )\
                                .join(Image,Image.id==cameraClusterSQ.c.image_id)\
                                .filter(cameraClusterSQ.c.trapgroup_id==trapgroup_id)\
                                .group_by(cameraClusterSQ.c.cameragroup_id,cameraClusterSQ.c.cluster_number)\
                                .order_by(cameraClusterSQ.c.timestamp,cameraClusterSQ.c.filename)\
                                .all()

    cameragroup_ids = [r[0] for r in db.session.query(Cameragroup.id).join(Camera).filter(Camera.trapgroup_id==trapgroup_id).distinct().all()]
    admin = db.session.query(User).filter(User.username=='Admin').first()
    last_sighting_time = dict.fromkeys(cameragroup_ids,datetime.utcfromtimestamp(0))
    last_sighting_index = dict.fromkeys(cameragroup_ids,False)
    if cameragroupClusters: last_row = cameragroupClusters[-1][-1]

    clusters = []
    cluster_image_ids = []
    cluster_start = None
    cluster_end = None
    images_start = None
    images_end = None
    for cameragroup_id, det_presence, start, end, image_ids, row_number in cameragroupClusters:
        
        image_ids = [int(image_id) for image_id in image_ids.split(',')]

        # Here we correct the pre-state based on time - a two-day old detection at a cameragroup is no longer relevent
        for cg_id in cameragroup_ids:
            if (start-last_sighting_time[cg_id]) > timedelta(minutes=Config.MAX_CLUSTER_MINUTES)/2:
                last_sighting_index[cg_id] = False

        # Here we check the state prior to the image - was it empty? In order for it to be empty, all cameras need to be seeing nothing
        # We then update the state, and again check if the site is now empty
        was_empty = all(map(lambda x: x == False, last_sighting_index.values()))
        if det_presence: last_sighting_time[cameragroup_id] = end
        last_sighting_index[cameragroup_id] = True if det_presence else False
        is_empty = all(map(lambda x: x == False, last_sighting_index.values()))

        # We then look for a delta in the emptyness state - if it changed, start a new cluster
        if (cluster_image_ids and (was_empty != is_empty)) or (row_number==last_row):
            if row_number==last_row:
                cluster_image_ids.extend(image_ids)
                if (cluster_start==None) or (start<cluster_start): cluster_start = start
                if (cluster_end==None) or (end>cluster_end): cluster_end = end

            # This means that we should never have more than query_limit image objects in memory
            if (images_end==None) or (cluster_end>images_end) or (cluster_start<images_start):
                
                if clusters:
                    # save and flush current clusters before fetching more data into memory
                    db.session.add_all(clusters)
                    db.session.commit()
                    clusters = []
                
                images_dictionary = db.session.query(
                                            Image,
                                            clusterInfoSQ.c.notes,
                                            clusterInfoSQ.c.user_id,
                                            clusterInfoSQ.c.timestamp,
                                            clusterInfoSQ.c.checked,
                                            clusterInfoSQ.c.er_ids
                                        )\
                                        .outerjoin(clusterInfoSQ,clusterInfoSQ.c.image_id==Image.id)\
                                        .join(Camera)\
                                        .filter(Camera.trapgroup_id==trapgroup_id)\
                                        .filter(Image.corrected_timestamp>=cluster_start)\
                                        .filter(or_(clusterInfoSQ.c.row_number==1,clusterInfoSQ.c.row_number==None))\
                                        .order_by(Image.corrected_timestamp,Image.filename)\
                                        .distinct().limit(query_limit).all()
                
                images_start = images_dictionary[0][0].corrected_timestamp
                images_end = images_dictionary[-1][0].corrected_timestamp
                images_dictionary = {item[0].id: item for item in images_dictionary}
            
            # This is a backstop for cases where the query_limit causes issues for giant surveys
            missing_images = [image_id for image_id in cluster_image_ids if image_id not in images_dictionary.keys()]
            if missing_images:
                images_dictionary2 = db.session.query(
                                                Image,
                                                clusterInfoSQ.c.notes,
                                                clusterInfoSQ.c.user_id,
                                                clusterInfoSQ.c.timestamp,
                                                clusterInfoSQ.c.checked,
                                                clusterInfoSQ.c.er_ids
                                            )\
                                            .outerjoin(clusterInfoSQ,clusterInfoSQ.c.image_id==Image.id)\
                                            .filter(Image.id.in_(missing_images))\
                                            .filter(or_(clusterInfoSQ.c.row_number==1,clusterInfoSQ.c.row_number==None))\
                                            .order_by(Image.corrected_timestamp,Image.filename)\
                                            .distinct().all()
                for item in images_dictionary2:
                    images_dictionary[item[0].id] = item
                images_dictionary2 = None

            cluster_images = [images_dictionary[image_id][0] for image_id in cluster_image_ids]
            cluster_images.sort(key=lambda image: image.corrected_timestamp)
            
            cluster_notes = None
            cluster_user_id = None
            cluster_timestamp = None
            cluster_checked = None
            cluster_er_ids = []
            image_subset = []
            for image in cluster_images:
                # Push the current set of images to a cluster if MAX_CLUSTER_MINUTES has been reached
                if image_subset and ((image.corrected_timestamp-image_subset[0].corrected_timestamp) > timedelta(minutes=Config.MAX_CLUSTER_MINUTES)):
                    if cluster_checked==None: cluster_checked = False
                    cluster = Cluster(
                                    task_id=task_id,
                                    notes=cluster_notes,
                                    user_id=cluster_user_id,
                                    timestamp=cluster_timestamp,
                                    checked=cluster_checked,
                                    examined=True
                                )
                    cluster.images = image_subset
                    if cluster_er_ids: cluster.earth_ranger_ids = db.session.query(ERangerID).filter(ERangerID.id.in_(cluster_er_ids)).all()
                    clusters.append(cluster)
                    image_subset = []
                    cluster_notes = None
                    cluster_user_id = None
                    cluster_timestamp = None
                    cluster_checked = None
                    cluster_er_ids = []
                
                # update cluster info
                image_notes = images_dictionary[image.id][1]
                image_user_id = images_dictionary[image.id][2]
                image_timestamp = images_dictionary[image.id][3]
                image_checked = images_dictionary[image.id][4]
                er_ids = images_dictionary[image.id][5]
                if er_ids: er_ids = [er_id for er_id in er_ids.split(',')]
                
                # AI labels are overwritten - so don't copy admin ID and timestamp
                if cluster_notes is None: cluster_notes = image_notes
                if (cluster_user_id is None) and (image_user_id!=admin.id): cluster_user_id = image_user_id
                if (cluster_timestamp is None) and (image_user_id!=admin.id): cluster_timestamp = image_timestamp
                if cluster_checked is None: cluster_checked = image_checked
                if er_ids: cluster_er_ids.extend(er_ids)

                image_subset.append(image)

            # Wrap up last cluster
            if image_subset:
                if cluster_checked==None: cluster_checked = False
                cluster = Cluster(
                                task_id=task_id,
                                notes=cluster_notes,
                                user_id=cluster_user_id,
                                timestamp=cluster_timestamp,
                                checked=cluster_checked,
                                examined=True
                            )
                cluster.images = image_subset
                if cluster_er_ids: cluster.earth_ranger_ids = db.session.query(ERangerID).filter(ERangerID.id.in_(cluster_er_ids)).all()
                clusters.append(cluster)

            cluster_image_ids = []
            cluster_start = None
            cluster_end = None

        cluster_image_ids.extend(image_ids)
        if (cluster_start==None) or (start<cluster_start): cluster_start = start
        if (cluster_end==None) or (end>cluster_end): cluster_end = end

    if clusters:
        db.session.add_all(clusters)
        db.session.commit()

    return True

@celery.task(bind=True,max_retries=2)
def add_labelgroups(self,survey_id,task_id):
    ''' Bulk adds missing labelgroups to the specified task. '''
    
    try:
        sq = db.session.query(Detection.id.label('detection_id'),Labelgroup.id.label('labelgroup_id'))\
                            .join(Labelgroup)\
                            .join(Image)\
                            .join(Camera)\
                            .join(Trapgroup)\
                            .filter(Trapgroup.survey_id==survey_id)\
                            .filter(Labelgroup.task_id==task_id)\
                            .subquery()
        
        while True:
            detections = db.session.query(Detection.id)\
                                .outerjoin(sq,sq.c.detection_id==Detection.id)\
                                .join(Image)\
                                .join(Camera)\
                                .join(Trapgroup)\
                                .filter(Trapgroup.survey_id==survey_id)\
                                .filter(sq.c.labelgroup_id==None)\
                                .distinct().limit(200000).all()
            
            if not detections: break

            insert_values = []
            for detection in detections:
                insert_values.append({
                    'task_id': task_id,
                    'detection_id': detection[0]
                })

            db.session.execute(insert(Labelgroup), insert_values)
            db.session.commit()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

def delete_old_clusters(task_id,trapgroup_id,query_limit):
    ''' Leaves only the latest cluster for a given task and trapgroup. '''

    clusterSQ = db.session.query(
                                Cluster.id.label('cluster_id'),
                                func.row_number().over(
                                    partition_by=Image.id,
                                    order_by=desc(Cluster.id)
                                ).label('row_number')
                            ).join(Image, Cluster.images)\
                            .join(Camera)\
                            .filter(Cluster.task_id == task_id)\
                            .filter(Camera.trapgroup_id == trapgroup_id)\
                            .subquery()
    
    while True:
        clusters = [r[0] for r in db.session.query(Cluster.id)\
                            .join(clusterSQ,clusterSQ.c.cluster_id==Cluster.id)\
                            .filter(clusterSQ.c.row_number>1)\
                            .distinct().limit(query_limit).all()]
        
        if not clusters: break

        for cid_chunk in chunker(clusters, 1000):
            delete_clusters(task_id=task_id, ids=cid_chunk)

        db.session.commit()

    return True

@celery.task(bind=True,max_retries=2)
def sync_labels(self,task_id,trapgroup_ids):
    '''
        Synchronises the labels between the specified task's labelgroups and clusters.
        -Labelgroup labels are first copied up to their clusters.
        -Then the cluster labels are then back propogated down to the labelgroups, where the labelgroups haven't been manually checked.
    '''

    try:
        # copy up labels from labelgroups to clusters
        labels = db.session.query(Label).filter(Label.task_id==task_id).distinct().all()
        labels.extend(db.session.query(Label).filter(Label.id.in_([GLOBALS.vhl_id,GLOBALS.nothing_id,GLOBALS.unknown_id,GLOBALS.knocked_id])).distinct().all())
        for label in labels:       
            cluster_ids = [r[0] for r in rDets(db.session.query(Cluster.id)\
                                .join(Image,Cluster.images)\
                                .join(Detection)\
                                .join(Labelgroup)\
                                .join(Camera)\
                                .filter(Camera.trapgroup_id.in_(trapgroup_ids))\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(Labelgroup.labels.contains(label))\
                                .filter(~Cluster.labels.contains(label)))\
                                .distinct().all()]
            
            insert_values = []
            for cluster_id in cluster_ids:
                insert_values.append({
                    'cluster_id': cluster_id,
                    'label_id': label.id
                })
            if insert_values: db.session.execute(insert(labelstable), insert_values)

        # Then copy labels back down to labelgroups where needed (checked==False)
        for label in labels:
            labelgroup_ids = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Camera)\
                                .join(Cluster,Image.clusters)\
                                .filter(Camera.trapgroup_id.in_(trapgroup_ids))\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(~Labelgroup.labels.contains(label))\
                                .filter(Cluster.labels.contains(label))\
                                .filter(Labelgroup.checked==False)\
                                .distinct().all()]
            
            insert_values = []
            for labelgroup_id in labelgroup_ids:
                insert_values.append({
                    'labelgroup_id': labelgroup_id,
                    'label_id': label.id
                })
            if insert_values: db.session.execute(insert(detectionLabels), insert_values)

        db.session.commit()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

@celery.task(bind=True,max_retries=2)
def sync_tags(self,task_id,trapgroup_ids):
    '''
        Synchronises the tags between the specified task's labelgroups and clusters.
        -Labelgroup tags are first copied up to their clusters.
        -Then the cluster tags are then back propogated down to the labelgroups.
    '''

    try:
        # copy up tags from labelgroups to the clusters
        task_tags = db.session.query(Tag).filter(Tag.task_id==task_id).distinct().all()
        for tag in task_tags:       
            cluster_ids = [r[0] for r in rDets(db.session.query(Cluster.id)\
                                .join(Image,Cluster.images)\
                                .join(Camera)\
                                .join(Detection)\
                                .join(Labelgroup)\
                                .filter(Camera.trapgroup_id.in_(trapgroup_ids))\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(Labelgroup.labels.contains(tag))\
                                .filter(~Cluster.labels.contains(tag)))\
                                .distinct().all()]
            
            insert_values = []
            for cluster_id in cluster_ids:
                insert_values.append({
                    'cluster_id': cluster_id,
                    'tag_id': tag.id
                })
            if insert_values: db.session.execute(insert(tags), insert_values)

        # copy back down tags (for later when we actually need this)
        for tag in task_tags:
            labelgroup_ids = [r[0] for r in db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Camera)\
                                .join(Cluster,Image.clusters)\
                                .filter(Camera.trapgroup_id.in_(trapgroup_ids))\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(~Labelgroup.labels.contains(tag))\
                                .filter(Cluster.labels.contains(tag))\
                                .distinct().all()]

                                # .filter(Labelgroup.checked==False)\
            
            insert_values = []
            for labelgroup_id in labelgroup_ids:
                insert_values.append({
                    'labelgroup_id': labelgroup_id,
                    'tag_id': tag.id
                })
            if insert_values: db.session.execute(insert(detectionTags), insert_values)
        
        db.session.commit()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

def add_new_task(survey_id, name, includes=None, translation=None, labels=None, parentLabel=False):
    ''' Wrapper function that adds the task before calling prepTask to do the heavy lifting '''
    
    task = db.session.query(Task).filter(Task.name==name).filter(Task.survey_id==survey_id).first()
    if task==None:
        task = Task(name=name, survey_id=survey_id, status='Preparing', tagging_time=0, test_size=0, size=200, parent_classification=parentLabel)
        db.session.add(task)
    
    if name!='default':
        survey = db.session.query(Survey).get(survey_id)
        survey.status = 'Preparing Annotation Set'
    
    db.session.commit()
    task_id = task.id

    # new tasks need to normally be added and return quickly
    if task.name=='default':
        prepTask(task.id)
    else:
        new_task_args = {'task_id': task.id,'includes': includes,'translation': translation,'labels': labels}
        GLOBALS.redisClient.set('new_task_{}'.format(task.id), json.dumps(new_task_args))
        prepTask.delay(task_id=task.id, includes=includes, translation=translation, labels=labels, auto_release=True)

    return task_id

def prepare_labelgroup_cluster_labels(task_id,trapgroup_id,query_limit,timestamp=None,added_files=False):
    ''' Prepares the labelgroups and clusters for re-clustering by removing AI, unknown and nothing labels. '''
    
    # Drop AI labels as the classifier might have seen a different cluster - these will be re-classified at the end
    # We don't need to worry about checked status because if a labelgroup is checked, its user ID will no longer be admin_id
    # downLabel needs to be excluded otherwise the knockdown is overwritten for admin-labelled clusters
    admin = db.session.query(User).filter(User.username=='Admin').first()
    downLabel = db.session.query(Label).get(GLOBALS.knocked_id)

    adminLabelgroupsSQ = db.session.query(Labelgroup.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Camera)\
                                .join(Cluster,Image.clusters)\
                                .join(Label,Labelgroup.labels)\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Cluster.user_id==admin.id)\
                                .filter(Camera.trapgroup_id==trapgroup_id)\
                                .filter(Label.id!=downLabel.id)

    if timestamp: adminLabelgroupsSQ = adminLabelgroupsSQ.filter(Image.corrected_timestamp>=timestamp)

    adminLabelgroupsSQ = adminLabelgroupsSQ.distinct().subquery()
    alg=db.session.query(detectionLabels).filter(detectionLabels.c.labelgroup_id.in_(select(adminLabelgroupsSQ.c.id))).delete(synchronize_session=False)
    if Config.DEBUGGING: print('{} detection labels deleted from admin labelgroups'.format(alg))

    # Drop unknown and nothing labels to be conservative - there could now be more info after a re-cluster
    nothingLabel = db.session.query(Label).get(GLOBALS.nothing_id)
    unknownLabel = db.session.query(Label).get(GLOBALS.unknown_id)
    skip_nothing_and_unknown = False
    if added_files:
        # if new files were added, only drop labels if there is an overlap in time
        skip_nothing_and_unknown = True

        imageSQ = db.session.query(Image.id).join(Cluster,Image.clusters).filter(Cluster.task_id==task_id).subquery()
        current_start, current_end = db.session.query(func.min(Image.corrected_timestamp), func.max(Image.corrected_timestamp))\
                                        .join(Camera)\
                                        .filter(Camera.trapgroup_id==trapgroup_id)\
                                        .filter(Image.corrected_timestamp!=None)\
                                        .join(imageSQ,imageSQ.c.id==Image.id)\
                                        .first()

        new_start, new_end = db.session.query(func.min(Image.corrected_timestamp), func.max(Image.corrected_timestamp))\
                                       .join(Camera)\
                                        .filter(Camera.trapgroup_id==trapgroup_id)\
                                        .filter(Image.corrected_timestamp!=None)\
                                        .outerjoin(imageSQ,imageSQ.c.id==Image.id)\
                                        .filter(imageSQ.c.id==None)\
                                        .first()

        if current_start and current_end and new_start and new_end:
            if not ((new_end + timedelta(minutes=1)) < current_start or (new_start - timedelta(minutes=1)) > (current_end)):
                skip_nothing_and_unknown = False
        
    if not skip_nothing_and_unknown:
        labelgroupsSQ = db.session.query(Labelgroup.id)\
                        .join(Detection)\
                        .join(Image)\
                        .join(Camera)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Camera.trapgroup_id==trapgroup_id)

        if timestamp: labelgroupsSQ = labelgroupsSQ.filter(Image.corrected_timestamp>=timestamp)

        labelgroupsSQ = labelgroupsSQ.distinct().subquery()

        # Delete nothing and unknown labels from labelgroups
        un_lg=db.session.query(detectionLabels)\
                .filter(detectionLabels.c.label_id.in_([nothingLabel.id, unknownLabel.id]))\
                .filter(detectionLabels.c.labelgroup_id.in_(select(labelgroupsSQ.c.id)))\
                .delete(synchronize_session=False)
        if Config.DEBUGGING: print('{} unknown and nothing labels deleted from labelgroups'.format(un_lg))

        # we need to do this for all clusters too - otherwise their username will be copied across and not be auto-classified
        clustersSQ = db.session.query(Cluster.id)\
                                .join(Image,Cluster.images)\
                                .join(Camera)\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Camera.trapgroup_id==trapgroup_id)\
                                .join(Label,Cluster.labels)\
                                .filter(Label.id==nothingLabel.id)

        if timestamp: clustersSQ = clustersSQ.filter(Image.corrected_timestamp>=timestamp)

        clustersSQ = clustersSQ.distinct().subquery()
        cq=db.session.query(Cluster).filter(Cluster.id.in_(select(clustersSQ.c.id))).update({Cluster.user_id: None, Cluster.timestamp: None}, synchronize_session=False)
        if Config.DEBUGGING: print('{} nothing clusters updated with user_id and timestamp set to None'.format(cq))

        clustersSQ = db.session.query(Cluster.id)\
                        .join(Image,Cluster.images)\
                        .join(Camera)\
                        .filter(Cluster.task_id==task_id)\
                        .filter(Camera.trapgroup_id==trapgroup_id)\
                        .join(Label,Cluster.labels)\
                        .filter(Label.id==unknownLabel.id)

        if timestamp: clustersSQ = clustersSQ.filter(Image.corrected_timestamp>=timestamp)

        clustersSQ = clustersSQ.distinct().subquery()
        cq=db.session.query(Cluster).filter(Cluster.id.in_(select(clustersSQ.c.id))).update({Cluster.user_id: None, Cluster.timestamp: None}, synchronize_session=False)
        if Config.DEBUGGING: print('{} unknown clusters updated with user_id and timestamp set to None'.format(cq))

        db.session.commit()
    return True

@celery.task(bind=True,max_retries=2,ignore_result=True)
def prepTask(self, task_id, includes=None, translation=None, labels=None, auto_release=False, trapgroup_ids=None, timestamp=None, bypass_update_statuses=False, added_files=False, drop_changed_labels=False):
    ''' Prepares/updates a task in terms of: labels, translations, clustering, labelgroups, classification & statuses '''
    
    try:
        if Config.DEBUGGING: starttime = time.time()

        query_limit = 20000
        task = db.session.query(Task).get(task_id)
        survey_id = task.survey_id
        trigger_source = task.survey.trigger_source

        image_count = task.survey.image_count if task.survey.image_count else 0
        frame_count = task.survey.frame_count if task.survey.frame_count else 0

        # If no trapgroups are specified, recluster the whole survey
        all_trapgroups = False
        if not trapgroup_ids: 
            trapgroup_ids = [r[0] for r in db.session.query(Trapgroup.id).filter(Trapgroup.survey_id==survey_id).distinct().all()]
            all_trapgroups = True

        # parallel = True
        # if (image_count+frame_count < 50000) or (len(trapgroup_ids)==1): parallel = False
        parallel = False #NOTE: Bypassing parallelisation for now - potential db issues 

        if labels:
            # This makes it indempotent
            if db.session.query(Label).filter(Label.task_id==task_id).first() == None:
                generateLabels(labels, task_id, {})
                setupTranslations(task_id, int(survey_id), translation, includes)

            db.session.commit()
            GLOBALS.redisClient.delete('new_task_{}'.format(task_id))

        if Config.DEBUGGING: print('{}: Added labels and translations for task {}'.format(time.time()-starttime,task_id))

        # bulk insert labelgroups (faster non-parallelised)
        add_labelgroups(survey_id,task_id)

        if Config.DEBUGGING: print('{}: Added labelgroups for task {}'.format(time.time()-starttime,task_id))

        # Get last cluster ID as a reference later on
        starting_last_cluster_id = db.session.query(Cluster.id).filter(Cluster.task_id==task_id).order_by(Cluster.id.desc()).first()
        if not starting_last_cluster_id:
            starting_last_cluster_id = 0
        else:
            starting_last_cluster_id = starting_last_cluster_id[0]

        # Cluster trapgroups
        if parallel:
            jobs = []
            for trapgroup_id in trapgroup_ids:
                jobs.append({'task': cluster_trapgroup, 'kwargs': {
                        'task_id': task_id,
                        'trapgroup_id': trapgroup_id,
                        'query_limit': query_limit,
                        'timestamp': timestamp,
                        'starting_last_cluster_id': starting_last_cluster_id,
                        'trigger_source': trigger_source,
                        'added_files': added_files
                }, 'queue': 'parallel'})

            db.session.remove()
            app.logger.info('Waiting for cluster trapgroup to complete')
            for job, response in wait_for_jobs(jobs):
                if response is None: continue
                if Config.DEBUGGING: print('Processed cluster trapgroup for task {} and trapgroup {}'.format(task_id, job['kwargs']['trapgroup_id']))
            app.logger.info('Cluster trapgroup completed')
        else:
            for trapgroup_id in trapgroup_ids:
                cluster_trapgroup(task_id,trapgroup_id,query_limit,timestamp,starting_last_cluster_id,trigger_source,added_files)

        if Config.DEBUGGING: print('{}: Finished clustering task {}'.format(time.time()-starttime,task_id))


        # If the clustering changed from timestamp shift, we only want to drop the labels from clusters that have changed.
        if drop_changed_labels:
            changed_clusters = []
            for trapgroup_id in trapgroup_ids:
                changed_clusters.extend(get_changed_clusters(task_id,trapgroup_id,starting_last_cluster_id))
            changed_clusters = list(set(changed_clusters))
            app.logger.info('There are {} changed clusters for task {}'.format(len(changed_clusters),task_id))
            if changed_clusters: drop_changed_cluster_labels(task_id,changed_clusters)  

        # Finally, cleanup all the old clusters
        # We don't necessarily know the number of clusters. So just keep the latest and delete everything else
        # We want to only delete the old clusters after all the new clusters have been added to avoid dropping info from clusters that exists across multiple trapgroups from
        # moving folders around.
        for trapgroup_id in trapgroup_ids:
            delete_old_clusters(task_id,trapgroup_id,query_limit)

        # Just check for and delete any imageless clusters for safety
        if db.session.query(Cluster.id).filter(Cluster.task_id==task_id).filter(~Cluster.images.any()).first():
            delete_clusters(task_id=task_id, empty=True)

        if Config.DEBUGGING: print('{}: finsihed deleting empty clusters for task {}'.format(time.time()-starttime,task_id))
        
        # clean up labelgroup and cluster labels
        if parallel:
            jobs = []
            for trapgroup_id in trapgroup_ids:
                jobs.append({'task': sync_labels, 'kwargs': {'task_id': task_id, 'trapgroup_ids': [trapgroup_id]}, 'queue': 'parallel'})

            db.session.remove()
            app.logger.info('Waiting for sync labels to complete')
            for job, response in wait_for_jobs(jobs):
                if response is None: continue
                if Config.DEBUGGING: print('Processed sync labels for task {} and trapgroup {}'.format(task_id, job['kwargs']['trapgroup_id']))
            app.logger.info('Sync labels completed')
        else:
            sync_labels(task_id,trapgroup_ids)

        if Config.DEBUGGING: print('{}: labels synchronised for task {}'.format(time.time()-starttime,task_id))

        # clean up labelgroup and cluster tags
        if parallel:
            jobs = []
            for trapgroup_id in trapgroup_ids:
                jobs.append({'task': sync_tags, 'kwargs': {'task_id': task_id, 'trapgroup_ids': [trapgroup_id]}, 'queue': 'parallel'})

            db.session.remove()
            app.logger.info('Waiting for sync tags to complete')
            for job, response in wait_for_jobs(jobs):
                if response is None: continue
                if Config.DEBUGGING: print('Processed sync tags for task {} and trapgroup {}'.format(task_id, job['kwargs']['trapgroup_id']))
            app.logger.info('Sync tags completed')
        else:
            sync_tags(task_id,trapgroup_ids)

        if Config.DEBUGGING: print('{}: tags synchronised for task {}'.format(time.time()-starttime,task_id))

        # perform the rest of the old import tasks
        if parallel:
            jobs = []
            for trapgroup_id in trapgroup_ids:
                jobs.append({'task': removeHumans, 'kwargs': {'task_id': task_id, 'trapgroup_ids': [trapgroup_id]}, 'queue': 'parallel'})

            db.session.remove()
            app.logger.info('Waiting for remove humans to complete')
            for job, response in wait_for_jobs(jobs):
                if response is None: continue
                if Config.DEBUGGING: print('Processed remove humans for task {} and trapgroup {}'.format(task_id, job['kwargs']['trapgroup_id']))
            app.logger.info('Remove humans completed')
        else:
            removeHumans(task_id,trapgroup_ids)

        if Config.DEBUGGING: print('{}: Humans removed from task task {}'.format(time.time()-starttime,task_id))

        # classification & status update - only if not a default task
        task = db.session.query(Task).get(task_id)
        if task.name!='default':
            # task.status = 'Auto-Classifying'
            # db.session.commit()

            if parallel:
                jobs = []
                for trapgroup_id in trapgroup_ids:
                    jobs.append({'task': classifyTask, 'kwargs': {'task': task_id, 'trapgroup_ids': [trapgroup_id]}, 'queue': 'parallel'})

                db.session.remove()
                app.logger.info('Waiting for classify task to complete')
                for job, response in wait_for_jobs(jobs):
                    if response is None: continue
                    if Config.DEBUGGING: print('Processed classify task for task {} and trapgroup {}'.format(task_id, job['kwargs']['trapgroup_id']))
                app.logger.info('Classify task completed')
            else:
                if all_trapgroups:
                    classifyTask(task=task_id)
                else:
                    classifyTask(task=task_id,trapgroup_ids=trapgroup_ids)
            if Config.DEBUGGING: print('{}: classified task {}'.format(time.time()-starttime,task_id))

            for trapgroup_id in trapgroup_ids:
                process_multi_labels(task_id=task_id,trapgroup_ids=[trapgroup_id])

            # We don't want to update the statuses in a knockdown scenario
            if not timestamp and not bypass_update_statuses: updateAllStatuses(task_id=task_id)

            if Config.DEBUGGING: print('{}: finished updating statuses for task {}'.format(time.time()-starttime,task_id))
        
        task = db.session.query(Task).get(task_id)
        if auto_release:
            task.status='Ready'
            task.survey.status = 'Ready'
        db.session.commit()

        if Config.DEBUGGING: print('{}: finished prepping task {}'.format(time.time()-starttime,task_id))

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

@celery.task(bind=True,max_retries=2)
def cluster_trapgroup(self,task_id,trapgroup_id,query_limit,timestamp,starting_last_cluster_id,trigger_source,added_files=False):
        
    try:
        # drop AI, nothing and unknown labels - to allow re-classification at end to work fully
        prepare_labelgroup_cluster_labels(task_id,trapgroup_id,query_limit,timestamp,added_files)

        # First handle timestampless images and videos
        cluster_timestampless(task_id,trapgroup_id,starting_last_cluster_id,query_limit)

        # Then, if motion-triggered, then do normal 60s image timestamp delta clustering
        if trigger_source == 'motion': time_based_clustering(task_id,trapgroup_id,query_limit,timestamp)

        # Then any remaining unclustered images will be clustered based on detection presence/absence
        # This will be all timestamped images in time-triggered data,
        # and all ong clusters in motion-triggered data
        det_presence_clustering(task_id,trapgroup_id,starting_last_cluster_id,query_limit,timestamp)

        # Finally, cleanup all the old clusters
        # We don't necessarily know the number of clusters. So just keep the latest and delete everything else
        # delete_old_clusters(task_id,trapgroup_id,query_limit)

        if Config.DEBUGGING: print('Finished clustering trapgroup {} for task {}'.format(trapgroup_id,task_id))

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

# def wait_for_parallel(results):
#     ''' Function that handels the waiting logic for the specified set of celry jobs. '''
#     # Using locking here as a workaround. Looks like celery result fetching is not threadsafe.
#     # See https://github.com/celery/celery/issues/4480
#     db.session.remove()
#     GLOBALS.lock.acquire()
#     with allow_join_result():
#         for result in results:
#             try:
#                 result.get()
#             except Exception:
#                 app.logger.info(' ')
#                 app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
#                 app.logger.info(traceback.format_exc())
#                 app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
#                 app.logger.info(' ')
            
#             result.forget()
#     GLOBALS.lock.release()
#     return True

def setupTranslations(task_id, survey_id, translations, includes):
    '''
    Sets up translations for a specified task. Additionally creates all translations for the child labels, and sets which labels must be auto-classified.
    
        Parameters:
            task_id (int): The task to set up translations for
            survey_id (int): The survey to set up translations for
            translations (dict): The translations to be set up
            includes (list): The list of species to be auto-classified
    '''
    classifications = db.session.query(Detection.classification).join(Image).join(Camera).join(Trapgroup).filter(Trapgroup.survey_id==survey_id).distinct().all()
    classifications = [r[0] for r in classifications if r[0]!=None]
    classifications.extend(translations.keys())
    classifications = list(set(classifications))    

    for classification in classifications:
        
        if classification in translations.keys():
            if translations[classification].lower() not in ['knocked down','nothing','vehicles/humans/livestock','unknown']:
                species = db.session.query(Label).filter(Label.task_id==task_id).filter(func.lower(Label.description)==func.lower(translations[classification])).first()
            else:
                species = db.session.query(Label).filter(func.lower(Label.description)==func.lower(translations[classification])).first()
        else:
            if classification.lower() not in ['knocked down','nothing','vehicles/humans/livestock','unknown']:
                species = db.session.query(Label).filter(Label.task_id==task_id).filter(func.lower(Label.description)==func.lower(classification)).first()
            else:
                species = db.session.query(Label).filter(func.lower(Label.description)==func.lower(classification)).first()

        if species:
            translation = Translation(classification=classification, label_id=species.id, task_id=task_id)
            db.session.add(translation)

            if classification.lower() in includes:
                translation.auto_classify = True

    # Translate children categories as well
    translations = db.session.query(Translation)\
                            .join(Label)\
                            .filter(Label.children.any())\
                            .filter(Label.task_id==task_id)\
                            .filter(Translation.task_id==task_id).all()
    for translation in translations:
        check = db.session.query(Translation)\
                        .filter(Translation.label_id==translation.label_id)\
                        .filter(Translation.classification!=translation.classification)\
                        .first()
        if (check==None) and (not checkChildTranslations(translation.label)):
            for child in translation.label.children:
                createChildTranslations(translation.classification,task_id,child)    

    return True

def generateLabels(labels, task_id, labelDictionary):
    '''Generates the specified labels for the requested task. Tunnels down repeatedly until all children labels are created.'''
    
    notYet = []
    for label in labels:
        valid_label = verify_label(label[0],label[1],label[2])
        if valid_label:
            if label[2] == 'Vehicles/Humans/Livestock':
                parent = db.session.query(Label).get(GLOBALS.vhl_id)
                newLabel = Label(description=label[0], hotkey=label[1], task_id=task_id, parent=parent)
                db.session.add(newLabel)
                labelDictionary[label[0]] = newLabel
            elif label[2] == 'None':
                newLabel = Label(description=label[0], hotkey=label[1], task_id=task_id, parent=None)
                db.session.add(newLabel)
                labelDictionary[label[0]] = newLabel
            else:
                if label[2] in labelDictionary.keys():
                    parent = labelDictionary[label[2]]
                    newLabel = Label(description=label[0], hotkey=label[1], task_id=task_id, parent=parent)
                    db.session.add(newLabel)
                    labelDictionary[label[0]] = newLabel
                else:
                    notYet.append(label)
    
    if len(notYet) > 0:
        generateLabels(notYet, task_id, labelDictionary)

    return True

# @celery.task(bind=True,max_retries=2)
# def removeHumans(self,task_id,trapgroup_ids=None):
#     '''Marks clusters from specified as containing humans if the majority of their detections are classified as non-animal by MegaDetector.'''

#     try:
#         admin = db.session.query(User.id).filter(User.username == 'Admin').first()
#         human_label = db.session.query(Label).get(GLOBALS.vhl_id)

#         sq = db.session.query(func.count(Detection.category).label('total_dets'),
#                                     func.count(func.nullif(Detection.category, 1)).label('non_animal_dets'),Cluster.id.label('cluster_id'))\
#                                     .join('image', 'clusters')\
#                                     .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
#                                     .filter(Detection.static==False)\
#                                     .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
#                                     .filter(~Cluster.labels.any())\
#                                     .filter(Cluster.task_id==task_id)\
#                                     .group_by(Cluster)\
#                                     .subquery()
        
#         clusters = db.session.query(Cluster)\
#                                     .join(sq,sq.c.cluster_id==Cluster.id)\
#                                     .filter(sq.c.non_animal_dets/sq.c.total_dets>0.5)

#         if trapgroup_ids: clusters = clusters.join(Image,Cluster.images).join(Camera).filter(Camera.trapgroup_id.in_(trapgroup_ids)).distinct()

#         clusters = clusters.all()

#         labelgroups = db.session.query(Labelgroup)\
#                                     .join(Detection)\
#                                     .join(Image)\
#                                     .join(Cluster,Image.clusters)\
#                                     .join(sq,sq.c.cluster_id==Cluster.id)\
#                                     .filter(sq.c.non_animal_dets/sq.c.total_dets>0.5)\
#                                     .filter(Labelgroup.task_id==task_id)

#         if trapgroup_ids: labelgroups = labelgroups.join(Camera).filter(Camera.trapgroup_id.in_(trapgroup_ids))

#         labelgroups = labelgroups.distinct().all()

#         for cluster in clusters:
#             cluster.labels = [human_label]
#             cluster.user_id = admin.id
#             cluster.timestamp = datetime.utcnow()

#         for labelgroup in labelgroups:
#             labelgroup.labels = [human_label]

#         db.session.commit()

#     except Exception as exc:
#         app.logger.info(' ')
#         app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
#         app.logger.info(traceback.format_exc())
#         app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
#         app.logger.info(' ')
#         self.retry(exc=exc, countdown= retryTime(self.request.retries))

#     finally:
#         db.session.remove()

#     return True

@celery.task(bind=True,max_retries=2)
def removeHumans(self,task_id,trapgroup_ids=None):
    '''Marks clusters from specified as containing humans if the majority of their detections are classified as non-animal by MegaDetector.'''

    try:
        admin = db.session.query(User.id).filter(User.username == 'Admin').first()

        sq = db.session.query(func.count(Detection.category).label('total_dets'),
                                    func.count(func.nullif(Detection.category, 1)).label('non_animal_dets'),Cluster.id.label('cluster_id'))\
                                    .join('image', 'clusters')\
                                    .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS))\
                                    .filter(Detection.static==False)\
                                    .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES))\
                                    .filter(~Cluster.labels.any())\
                                    .filter(Cluster.task_id==task_id)\
                                    .group_by(Cluster)\
                                    .subquery()
        
        #NOTE Labelgroups should be done first because of sq looking for clusters without labels 
        while True:
            labelgroups = db.session.query(Labelgroup.id)\
                                        .join(Detection)\
                                        .join(Image)\
                                        .join(Cluster,Image.clusters)\
                                        .join(sq,sq.c.cluster_id==Cluster.id)\
                                        .filter(sq.c.non_animal_dets/sq.c.total_dets>0.5)\
                                        .filter(Labelgroup.task_id==task_id)\
                                        .filter(~Labelgroup.labels.any())

            if trapgroup_ids: labelgroups = labelgroups.join(Camera).filter(Camera.trapgroup_id.in_(trapgroup_ids))

            labelgroups = [r[0] for r in labelgroups.distinct().limit(20000).all()]

            if not labelgroups: break

            insert_values = []
            for labelgroup_id in labelgroups:
                insert_values.append({
                    'labelgroup_id': labelgroup_id,
                    'label_id': GLOBALS.vhl_id
                })
            db.session.execute(insert(detectionLabels), insert_values)
            db.session.commit()

        while True:
            clusters = db.session.query(Cluster.id)\
                                    .join(sq,sq.c.cluster_id==Cluster.id)\
                                    .filter(sq.c.non_animal_dets/sq.c.total_dets>0.5)\
                                    .filter(~Cluster.labels.any())\
                                    .filter(Cluster.task_id==task_id)

            if trapgroup_ids: clusters = clusters.join(Image,Cluster.images).join(Camera).filter(Camera.trapgroup_id.in_(trapgroup_ids))

            clusters = [r[0] for r in clusters.distinct().limit(20000).all()]

            if not clusters: break

            insert_values = []
            for cluster_id in clusters:
                insert_values.append({
                    'cluster_id': cluster_id,
                    'label_id': GLOBALS.vhl_id
                })
            db.session.execute(insert(labelstable), insert_values)

            update_values = []
            date = datetime.utcnow()
            for cluster_id in clusters:
                update_values.append({
                    'id': cluster_id,
                    'user_id': admin.id,
                    'timestamp': date
                })
            if update_values:
                db.session.bulk_update_mappings(Cluster, update_values)
            
            db.session.commit()

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

@celery.task(bind=True,max_retries=5,ignore_result=True)
def launch_task(self,task_id,classify=False):
    '''Celery task for launching the specified task for annotation.'''

    try:
        app.logger.info('Started LaunchTask for task {}'.format(task_id))

        if classify:
            classifyTask(int(task_id))

        task = db.session.query(Task).get(task_id)
        taggingLevel = task.tagging_level
        isBounding = task.is_bounding
        newIndividualsAdded = False

        if task.status != 'PENDING':
            task.status = 'PENDING'
            task.survey.status = 'Launched'
            for tsk in task.sub_tasks:
                tsk.status = 'ID Processing'
                tsk.survey.status = 'Launched'

            db.session.commit()

        if task.jobs_finished == None:
            task.jobs_finished = 0

        # Do some prep for individual ID tasks
        if ',' in taggingLevel:
            tL = re.split(',',taggingLevel)
            species = tL[1]

            if tL[0] == '-4':
                label = db.session.query(Label).filter(Label.task==task).filter(Label.description==species).first()

                #Start calculating detection similarities in the background
                # if tL[4]=='h':
                #     calculate_detection_similarities.delay(task_ids=[task_id],species=label.description,algorithm='hotspotter')
                # elif tL[4]=='n':
                #     calculate_detection_similarities.delay(task_ids=[task_id],species=label.description,algorithm='none')
                # Do not stamp Label.algorithm here — calculate_detection_similarities writes it only after a successful calc
                task.status = 'Processing'
                db.session.commit()
                if tL[4]=='h':
                    process_detections_for_individual_id([task_id],species)
                elif tL[4]=='m':
                    process_detections_for_miewid([task_id],species)
                elif tL[4]=='n':
                    process_detections_for_individual_id([task_id],species,pose_only=True)
                task = db.session.query(Task).get(task_id)
                if tL[3] == 'a':
                    sq = db.session.query(Cluster.id.label('clusterID'),Detection.id.label('detID'),func.count(distinct(Detection.id)).label('detCount'),func.count(distinct(Image.id)).label('imCount'))\
                                        .join(Image,Cluster.images)\
                                        .join(Detection)\
                                        .join(Labelgroup)\
                                        .filter(Labelgroup.labels.contains(label))\
                                        .filter(Labelgroup.task_id==task_id)\
                                        .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                                        .filter(Detection.static == False) \
                                        .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                                        .filter(Cluster.task_id==task_id)\
                                        .group_by(Cluster.id)\
                                        .subquery()

                    individualsSQ = db.session.query(Individual)\
                                    .filter(Individual.species==species)\
                                    .filter(Individual.tasks.contains(task))\
                                    .subquery()

                    detections = db.session.query(Detection)\
                                        .join(sq,sq.c.detID==Detection.id)\
                                        .outerjoin(individualsSQ,Detection.individuals)\
                                        .join(Labelgroup)\
                                        .filter(Labelgroup.labels.contains(label))\
                                        .filter(Labelgroup.task_id==task_id)\
                                        .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                                        .filter(Detection.static == False) \
                                        .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                                        .filter(individualsSQ.c.id==None)\
                                        .filter(or_(sq.c.detCount==1,sq.c.imCount==1))\
                                        .distinct().all()

                    admin = db.session.query(User).filter(User.username == 'Admin').first()
                    for detection in detections:
                        newIndividual = Individual( species=species,
                                                    user_id=admin.id,
                                                    timestamp=datetime.utcnow())

                        db.session.add(newIndividual)
                        db.session.flush()
                        newIndividual.name = str(newIndividual.id)
                        newIndividual.detections = [detection]
                        newIndividual.tasks = [task]
                        newIndividualsAdded = True

                    # db.session.commit()

                unidentifiable = db.session.query(Individual).filter(Individual.tasks.contains(task)).filter(Individual.species==species).filter(Individual.name=='unidentifiable').first()
                if unidentifiable == None:
                    unidentifiable = Individual(
                        name = 'unidentifiable',
                        species = species
                    )
                    db.session.add(unidentifiable)
                    unidentifiable.tasks = [task]

                # db.session.commit()

            elif tL[0] == '-5':
                task_ids = [r.id for r in task.sub_tasks]
                task_ids.append(task.id)

                # Algo mismatch and/or incomplete current-source DetSim coverage → fill before -5 work
                algorithm = None
                if len(tL) > 4:
                    algorithm = {'h': 'hotspotter', 'm': 'miewid', 'n': 'none'}.get(tL[4])
                if algorithm:
                    from app.functions.individualID import species_detection_sims_stale, calculate_detection_similarities
                    calc_task_ids = [task.id] + [r.id for r in task.sub_tasks]
                    if species_detection_sims_stale(calc_task_ids, species, algorithm):
                        app.logger.info(
                            'DetSim update needed for {} on task {} (algo={} / current source); recalculating before -5'.format(
                                species, task_id, algorithm
                            )
                        )
                        task.status = 'Processing'
                        task.survey.status = 'processing'
                        for st in task.sub_tasks:
                            st.survey.status = 'processing'
                        db.session.commit()
                        calculate_detection_similarities.delay(
                            task_ids=calc_task_ids, species=species, algorithm=algorithm
                        )
                        return True

                # check if indsims are actually there - specifically for post timestamp edits
                if len(task_ids)==1:
                    # check = db.session.query(IndSimilarity)\
                    #                 .join(Individual, IndSimilarity.individual_1==Individual.id)\
                    #                 .join(Task,Individual.tasks)\
                    #                 .filter(Task.id.in_(task_ids))\
                    #                 .filter(Individual.species==species)\
                    #                 .first()
                    # if check==None:
                    #     calculate_individual_similarities(task.id,species)
                    #     task = db.session.query(Task).get(task_id)

                    individuals = db.session.query(Individual)\
                                    .join(Task,Individual.tasks)\
                                    .filter(Individual.species==species)\
                                    .filter(Individual.active==True)\
                                    .filter(Individual.name!='unidentifiable')\
                                    .filter(Task.id.in_(task_ids))\
                                    .subquery()

                    indsims1 = db.session.query(Individual.id.label('indID1'), func.count(distinct(IndSimilarity.id)).label('simCount'))\
                                    .join(IndSimilarity,IndSimilarity.individual_1==Individual.id)\
                                    .join(individuals,IndSimilarity.individual_2==individuals.c.id)\
                                    .join(Task,Individual.tasks)\
                                    .filter(Individual.species==species)\
                                    .filter(Individual.active==True)\
                                    .filter(Individual.name!='unidentifiable')\
                                    .filter(Task.id.in_(task_ids))\
                                    .group_by(Individual.id)\
                                    .subquery()

                    indsims2 = db.session.query(Individual.id.label('indID2'), func.count(distinct(IndSimilarity.id)).label('simCount'))\
                                    .join(IndSimilarity,IndSimilarity.individual_2==Individual.id)\
                                    .join(individuals,IndSimilarity.individual_1==individuals.c.id)\
                                    .join(Task,Individual.tasks)\
                                    .filter(Individual.species==species)\
                                    .filter(Individual.active==True)\
                                    .filter(Individual.name!='unidentifiable')\
                                    .filter(Task.id.in_(task_ids))\
                                    .group_by(Individual.id)\
                                    .subquery()

                    indsims_counts = db.session.query(Individual.id, func.coalesce(indsims1.c.simCount,0) + func.coalesce(indsims2.c.simCount,0))\
                                    .join(Task,Individual.tasks)\
                                    .outerjoin(indsims1,Individual.id==indsims1.c.indID1)\
                                    .outerjoin(indsims2,Individual.id==indsims2.c.indID2)\
                                    .filter(Individual.species==species)\
                                    .filter(Individual.active==True)\
                                    .filter(Individual.name!='unidentifiable')\
                                    .filter(Task.id.in_(task_ids))\
                                    .distinct().all()

                    check = False 
                    req_count = len(indsims_counts) - 1
                    if len(indsims_counts) > 1:
                        for counts in indsims_counts:
                            if counts[1] < req_count:
                                check = True
                                break

                    if check:
                        from app.functions.individualID import calculate_individual_similarities
                        # algorithm defaults to None → Label.algorithm fallback inside the task
                        calculate_individual_similarities(task.id, species, algorithm=algorithm)
                        task = db.session.query(Task).get(task_id)

                # Define quantile thresholds
                desired_quantiles = Config.ID_QUANTILES
                OtherIndividual = alias(Individual)
                scores = [r[0] for r in db.session.query(IndSimilarity.score)\
                                            .join(Individual,Individual.id==IndSimilarity.individual_1)\
                                            .join(Task,Individual.tasks)\
                                            .join(OtherIndividual,IndSimilarity.individual_2==OtherIndividual.c.id)\
                                            .join(individualTasks,individualTasks.c.individual_id==OtherIndividual.c.id)\
                                            .filter(Task.id.in_(task_ids))\
                                            .filter(individualTasks.c.task_id.in_(task_ids))\
                                            .filter(Individual.species==species)\
                                            .filter(OtherIndividual.c.species==species)\
                                            .filter(IndSimilarity.score>=0)\
                                            .filter(Individual.active==True)\
                                            .filter(OtherIndividual.c.active==True)\
                                            .filter(Individual.name!='unidentifiable')\
                                            .filter(OtherIndividual.c.name!='unidentifiable')\
                                            .distinct().all()]
                
                quantiles = {}
                if scores:
                    for n in desired_quantiles:
                        if n == 0:
                            quantiles[n] = 0
                        else:
                            quantiles[n] = math.trunc(numpy.quantile(scores,n/100) * 100) / 100 # Truncate to 2 decimal places
                else:
                    desired_quantiles = [0]
                    quantiles = {0:0}

                GLOBALS.redisClient.set('quantiles_'+str(task_id),str(quantiles))
                
                threshold = quantiles[desired_quantiles[0]]
                tL[2] = str(threshold)
                if task.sub_tasks:
                    tL[3] = str(desired_quantiles[0])
                else:
                    tL.append(str(desired_quantiles[0]))
                task.tagging_level = ','.join(tL)
                taggingLevel = task.tagging_level

                skips = db.session.query(IndSimilarity)\
                                .join(Individual, IndSimilarity.individual_1==Individual.id)\
                                .join(Task,Individual.tasks)\
                                .join(OtherIndividual,IndSimilarity.individual_2==OtherIndividual.c.id)\
                                .join(individualTasks,individualTasks.c.individual_id==OtherIndividual.c.id)\
                                .filter(Task.id.in_(task_ids))\
                                .filter(Individual.species==species)\
                                .filter(IndSimilarity.skipped==True)\
                                .filter(individualTasks.c.task_id.in_(task_ids))\
                                .filter(OtherIndividual.c.species==species)\
                                .distinct().all()
                
                for skip in skips:
                    skip.skipped = False

                GLOBALS.redisClient.delete('active_individuals_'+str(task.id))
                GLOBALS.redisClient.delete('active_indsims_'+str(task.id))

                # db.session.commit()
        
        # Process multi labels for  Multi-Species Differentiation
        if '-1' in taggingLevel and isBounding:
            trapgroup_ids = [r[0] for r in db.session.query(Trapgroup.id).join(Survey).join(Task).filter(Task.id==task_id).distinct().all()]
            for trapgroup_id in trapgroup_ids:
                process_multi_labels(task_id=task_id,trapgroup_ids=[trapgroup_id])

        # Mark clusters that need to be examined
        if '-5' in taggingLevel:
            cluster_count = checkForIdWork(task_ids,species,tL[2])

            if cluster_count == 0:
                # Release task if the are no clusters to annotate
                updateAllStatuses(task_id=task_id)
                GLOBALS.redisClient.delete('quantiles_'+str(task_id))
                task = db.session.query(Task).get(task_id)
                task.status = 'SUCCESS'
                task.survey.status = 'Ready'
                for tsk in task.sub_tasks:
                    tsk.status = 'SUCCESS'
                    tsk.survey.status = 'Ready'
                db.session.commit()
                return True

        else:
            for cluster in task.clusters:
                cluster.examined = True
                cluster.skipped = False

            if '-3' in taggingLevel:
                # this query can get way too slow (as in hours) if its for the entire survey
                # clusters = []
                # trapgroup_ids = [r[0] for r in db.session.query(Trapgroup.id).join(Survey).join(Task).filter(Task.id==task_id).distinct().all()]
                # for trapgroup_id in trapgroup_ids:
                #     clusters.extend(
                #             taggingLevelSQ(
                #                 db.session.query(Cluster)\
                #                             .join(Image,Cluster.images)\
                #                             .join(Camera)\
                #                             .filter(Camera.trapgroup_id==trapgroup_id)\
                #                             .filter(Cluster.task_id==task_id)
                #             ,'-3',False,task_id,trapgroup_id).distinct().all()
                #         )
                sq = db.session.query(Cluster).filter(Cluster.task_id==task_id)
                sq = taggingLevelSQ(sq,'-3',False,task_id)
                clusters = sq.distinct().all()

            else:
                sq = db.session.query(Cluster) \
                    .join(Image, Cluster.images) \
                    .join(Detection)

                sq = taggingLevelSQ(sq,taggingLevel,isBounding,task_id)

                # if '-6' in taggingLevel:
                #     # NOTE: This is not currently used (is for check masked sightings)
                #     clusters = sq.filter(Cluster.task_id == task_id) \
                #                     .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                #                     .filter(Detection.static == False) \
                #                     .filter(Detection.status == 'masked') \
                #                     .distinct().all()

                if '-7' in taggingLevel:	
                    clusters = sq.filter(Cluster.task_id == task_id).distinct().all()
                else:
                    clusters = sq.filter(Cluster.task_id == task_id) \
                                    .filter(or_(and_(Detection.source==model,Detection.score>Config.DETECTOR_THRESHOLDS[model]) for model in Config.DETECTOR_THRESHOLDS)) \
                                    .filter(Detection.static == False) \
                                    .filter(~Detection.status.in_(Config.DET_IGNORE_STATUSES)) \
                                    .distinct().all()

            cluster_count = len(clusters)

            if cluster_count == 0:
                # Release task if the are no clusters to annotate
                updateAllStatuses(task_id=task_id)
                task = db.session.query(Task).get(task_id)
                task.status = 'SUCCESS'
                task.survey.status = 'Ready'
                for tsk in task.sub_tasks:
                    tsk.status = 'SUCCESS'
                    tsk.survey.status = 'Ready'

                if newIndividualsAdded and '-4' in task.tagging_level:
                    tL = re.split(',',task.tagging_level)
                    species = tL[1]
                    task.survey.status = 'processing'
                    from app.functions.individualID import calculate_detection_similarities
                    if tL[4]=='h':
                        calculate_detection_similarities.delay(task_ids=[task_id],species=species,algorithm='hotspotter')
                    elif tL[4]=='m':
                        calculate_detection_similarities.delay(task_ids=[task_id],species=species,algorithm='miewid')
                    elif tL[4]=='n':
                        calculate_detection_similarities.delay(task_ids=[task_id],species=species,algorithm='none')

                db.session.commit()
                return True

            # for chunk in chunker(clusters,2500):
            for cluster in clusters:
                cluster.examined = False
                cluster.required_images = []
            # db.session.commit()

        task.cluster_count = cluster_count
        db.session.commit()

        # if not (any(item in taggingLevel for item in ['-4','-5','-6']) or isBounding):
        if not (any(item in taggingLevel for item in ['-4','-5','-7','-9']) or isBounding):
            jobs = []
            trapgroup_ids = [r[0] for r in db.session.query(Trapgroup.id).filter(Trapgroup.survey_id==task.survey_id).distinct().all()]
            for trapgroup_id in trapgroup_ids:
                jobs.append({'task': prep_required_images, 'kwargs': {'task_id': task_id, 'trapgroup_id':trapgroup_id}, 'queue': 'parallel'})

            if jobs:
                db.session.remove()
                app.logger.info('Waiting for prep required images to complete')
                for job, response in wait_for_jobs(jobs):
                    if response is None: continue
                    if Config.DEBUGGING: print('Prepped required images for trapgroup {}'.format(job['kwargs']['trapgroup_id']))
                app.logger.info('Prep required images completed')

        task = db.session.query(Task).get(task_id)

        for trapgroup in task.survey.trapgroups:

            # if '-5' in taggingLevel:
                # OtherIndividual = alias(Individual)

                # sq1 = db.session.query(Individual.id.label('indID1'))\
                #                 .join(Task,Individual.tasks)\
                #                 .join(IndSimilarity,IndSimilarity.individual_1==Individual.id)\
                #                 .join(OtherIndividual,OtherIndividual.c.id==IndSimilarity.individual_2)\
                #                 .filter(OtherIndividual.c.active==True)\
                #                 .filter(OtherIndividual.c.name!='unidentifiable')\
                #                 .filter(IndSimilarity.score>=tL[2])\
                #                 .filter(IndSimilarity.skipped==False)\
                #                 .filter(Task.id.in_(task_ids))\
                #                 .filter(Individual.species==species)\
                #                 .filter(Individual.active==True)\
                #                 .filter(Individual.name!='unidentifiable')\
                #                 .group_by(Individual.id)\
                #                 .subquery()

                # sq2 = db.session.query(Individual.id.label('indID2'))\
                #                 .join(Task,Individual.tasks)\
                #                 .join(IndSimilarity,IndSimilarity.individual_2==Individual.id)\
                #                 .join(OtherIndividual,OtherIndividual.c.id==IndSimilarity.individual_1)\
                #                 .filter(OtherIndividual.c.active==True)\
                #                 .filter(OtherIndividual.c.name!='unidentifiable')\
                #                 .filter(IndSimilarity.score>=tL[2])\
                #                 .filter(IndSimilarity.skipped==False)\
                #                 .filter(Task.id.in_(task_ids))\
                #                 .filter(Individual.species==species)\
                #                 .filter(Individual.active==True)\
                #                 .filter(Individual.name!='unidentifiable')\
                #                 .group_by(Individual.id)\
                #                 .subquery()

                # clusterCount = db.session.query(Individual)\
                #                 .outerjoin(sq1,sq1.c.indID1==Individual.id)\
                #                 .outerjoin(sq2,sq2.c.indID2==Individual.id)\
                #                 .join(Detection,Individual.detections)\
                #                 .join(Image)\
                #                 .join(Camera)\
                #                 .filter(Camera.trapgroup_id==trapgroup.id)\
                #                 .filter(or_(sq1.c.indID1!=None, sq2.c.indID2!=None))\
                #                 .count()
            # else:

            if '-5' not in taggingLevel:
                clusterCount = db.session.query(Cluster)\
                            .join(Image,Cluster.images)\
                            .join(Camera)\
                            .filter(Camera.trapgroup==trapgroup)\
                            .filter(Cluster.task_id == task_id)\
                            .filter(Cluster.examined==False)\
                            .count()

                if clusterCount != 0:
                    trapgroup.active = True
                    GLOBALS.redisClient.rpush('trapgroups_'+str(task.survey_id),trapgroup.id)
                else:
                    trapgroup.active = False

            trapgroup.processing = False
            trapgroup.queueing = False
            trapgroup.user_id = None

        task.status = 'PROGRESS'
        db.session.commit()

        # populateMutex(int(task_id))

    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown= retryTime(self.request.retries))

    finally:
        db.session.remove()

    return True

def parse_depth_species_list(species_param):
    '''
    Accepts a single species string, a list, or a JSON array string.
    Returns a deduplicated list of non-empty species names.
    '''
    if species_param is None:
        return []
    if isinstance(species_param, list):
        species_list = species_param
    else:
        species_param = species_param.strip()
        if not species_param:
            return []
        if species_param.startswith('['):
            try:
                species_list = json.loads(species_param)
            except (ValueError, json.JSONDecodeError):
                return []
        else:
            species_list = [species_param]
    if not isinstance(species_list, list):
        species_list = [species_list]
    species_list = [str(s).strip() for s in species_list if str(s).strip()]
    return list(dict.fromkeys(species_list))


def depth_task_eligibility(unlabelled_animal_cluster_count):
    '''
    Depth estimation requires top-level species annotation to be complete on the task.
    Returns (eligible, message).
    '''
    if unlabelled_animal_cluster_count is None:
        return False, (
            'Top-level annotation counts are still being calculated for this '
            'annotation set. Please try again later.'
        )
    if unlabelled_animal_cluster_count != 0:
        return False, (
            'Top-level species annotation is not complete for this annotation set '
            '({} cluster(s) remaining).'.format(unlabelled_animal_cluster_count)
        )
    return True, None


def _depth_exclusion_reason(sightings_total, cal_count, cal_with_bbox, height_ready, launchable):
    '''Human-readable exclusion reason for a cameragroup preview row.'''
    if launchable:
        return None
    reasons = []
    if sightings_total == 0:
        reasons.append('No matching detections')
    if cal_count == 0:
        reasons.append('No calibration images')
    elif cal_with_bbox == 0:
        reasons.append('No calibration images with bounding boxes')
    elif sightings_total > 0:
        if height_ready:
            reasons.append('All matching detections already have distances, shoulder height, and back length')
        else:
            reasons.append('All matching detections already have distances and no eligible calibration images with heights')
    if not reasons:
        reasons.append('Not eligible')
    return '; '.join(reasons)

def _calibration_image_has_bbox(cal):
    '''True if calibration image has all bbox coordinates set.'''
    return (
        cal.top is not None
        and cal.left is not None
        and cal.bottom is not None
        and cal.right is not None
    )


def _detection_has_bbox(left, right, top, bottom):
    '''True if detection has all bbox coordinates set.'''
    return (
        left is not None
        and right is not None
        and top is not None
        and bottom is not None
    )


def _depth_species_label_ids(task_ids, species_list):
    '''
    Resolve selected species names to label IDs, including children (same pattern as
    analysis / TTE via getChildList). Global labels (task_id None) expand under each task.
    '''
    if not species_list or not task_ids:
        return []
    labels = (
        db.session.query(Label)
        .filter(Label.description.in_(species_list))
        .filter(or_(Label.task_id.in_(task_ids), Label.task_id == None))
        .all()
    )
    label_list = []
    for label in labels:
        label_list.append(label.id)
        if label.task_id is not None:
            label_list.extend(getChildList(label, int(label.task_id)))
        else:
            for task_id in task_ids:
                label_list.extend(getChildList(label, int(task_id)))
    return list(set(label_list))


def _depth_matching_detection_query(survey_id, cg_id, task_ids, species_list):
    '''
    Base query for detections matching survey/cameragroup/task/species for depth estimation.
    Selected species include child labels (e.g. Antelope → Impala), matching analysis types.
    Applies the same relevant-detection filters as rDets / updateAllStatuses distance counts.
    '''
    label_list = _depth_species_label_ids(task_ids, species_list)
    if not label_list:
        label_list = [-1]
    return rDets(
        db.session.query(Detection)
        .join(Image, Detection.image_id == Image.id)
        .join(Camera, Image.camera_id == Camera.id)
        .join(Trapgroup, Camera.trapgroup_id == Trapgroup.id)
        .join(Labelgroup, Labelgroup.detection_id == Detection.id)
        .join(Task, Labelgroup.task_id == Task.id)
        .join(Label, Labelgroup.labels)
        .filter(Trapgroup.survey_id == survey_id)
        .filter(Camera.cameragroup_id == cg_id)
        .filter(Task.id.in_(task_ids))
        .filter(Label.id.in_(label_list))
    )


def _depth_mode_cal_count(cal_counts):
    '''
    Mode of calibration-image counts among valid cameras.
    On a frequency tie, prefer the larger count so "expected" reflects the
    higher typical calibration set size.
    '''
    if not cal_counts:
        return None
    frequencies = {}
    for count in cal_counts:
        frequencies[count] = frequencies.get(count, 0) + 1
    max_freq = max(frequencies.values())
    mode_candidates = [c for c, freq in frequencies.items() if freq == max_freq]
    return max(mode_candidates)


def depth_estimation_preview(survey_id, task_ids, species_list):
    '''
    Read-only preview of what launch_depth_estimation would process.
    Does not enqueue celery tasks.

    Returns one row per cameragroup in the survey (shown as "camera" in the UI),
    grouped by trapgroup site for display.

    Sighting counts are split into detections that already have Detection.distance
    and those that do not. Only the latter are launchable / sent for depth estimation.

    Each camera also reports the distinct positive calibration heights on its
    images (heights) and how many images have one (cal_with_height). A camera
    with at least one height is eligible for height estimation alongside distance
    estimation. Differing heights are allowed and are not an exclusion reason.

    Cameras with fewer calibration images than the mode across all cameras
    are flagged (cal_below_mode) for UI highlighting.
    '''
    cg_rows = (
        db.session.query(Cameragroup.id, Cameragroup.name)
        .join(Camera, Camera.cameragroup_id == Cameragroup.id)
        .join(Trapgroup, Trapgroup.id == Camera.trapgroup_id)
        .filter(Trapgroup.survey_id == survey_id)
        .distinct()
        .order_by(Cameragroup.name)
        .all()
    )

    cameras_launchable = 0
    cal_images_missing_bbox = 0
    camera_rows = []

    for cg_id, cg_name in cg_rows:
        primary_site = (
            db.session.query(func.min(Trapgroup.tag))
            .join(Camera, Camera.trapgroup_id == Trapgroup.id)
            .filter(Camera.cameragroup_id == cg_id)
            .filter(Trapgroup.survey_id == survey_id)
            .scalar()
        ) or ''

        matching = _depth_matching_detection_query(survey_id, cg_id, task_ids, species_list)
        no_keypoints = ~Detection.pose_keypoints.any()
        sightings_with_depth = (
            matching.filter(Detection.distance != None)
            .with_entities(func.count(distinct(Detection.id)))
            .scalar()
        ) or 0
        sightings_without_depth = (
            matching.filter(Detection.distance == None)
            .with_entities(func.count(distinct(Detection.id)))
            .scalar()
        ) or 0
        sightings_with_height = (
            matching.filter(or_(
                Detection.pose_keypoints.any(),
                and_(
                    Detection.shoulder_height == 0,
                    Detection.back_length == 0,
                    Detection.tail_height == 0,
                ),
            ))
            .with_entities(func.count(distinct(Detection.id)))
            .scalar()
        ) or 0
        # A stored keypoint means the sighting was already measured or edited,
        # so a missing body measurement is not sent again.
        sightings_missing_measurements = (
            matching.filter(no_keypoints).filter(or_(
                Detection.shoulder_height == None,
                Detection.back_length == None,
                Detection.tail_height == None,
            ))
            .with_entities(func.count(distinct(Detection.id)))
            .scalar()
        ) or 0

        cal_rows = (
            db.session.query(CalibrationImage)
            .filter(CalibrationImage.cameragroup_id == cg_id)
            .all()
        )

        cal_count = len(cal_rows)
        cal_with_bbox = 0
        cal_missing_bbox = 0
        cal_with_height = 0
        heights = []
        for cal in cal_rows:
            if cal.top is None or cal.left is None or cal.bottom is None or cal.right is None:
                cal_missing_bbox += 1
            else:
                cal_with_bbox += 1
            if cal.height is not None and float(cal.height) > 0:
                cal_with_height += 1
                value = float(cal.height)
                if not any(abs(value - existing) < 1e-6 for existing in heights):
                    heights.append(value)
        heights.sort()
        height_ready = any(
            cal.distance is not None
            and cal.height is not None
            and float(cal.height) > 0
            and cal.top is not None
            and cal.left is not None
            and cal.bottom is not None
            and cal.right is not None
            for cal in cal_rows
        )
        needs_distance = sightings_without_depth > 0 and cal_with_bbox > 0
        needs_height = height_ready and sightings_missing_measurements > 0 and cal_with_bbox > 0
        launchable = needs_distance or needs_height
        if launchable:
            cameras_launchable += 1
            cal_images_missing_bbox += cal_missing_bbox

        camera_rows.append({
            'cameragroup_id': cg_id,
            'site': primary_site,
            'name': cg_name,
            'sightings_with_depth': sightings_with_depth,
            'sightings_without_depth': sightings_without_depth,
            'sightings_with_height': sightings_with_height,
            # trap_count kept as detections that would actually be processed
            'trap_count': sightings_without_depth,
            'cal_count': cal_count,
            'cal_missing_bbox': cal_missing_bbox,
            'cal_with_height': cal_with_height,
            'heights': heights,
            'needs_distance': needs_distance,
            'needs_height': needs_height,
            'launchable': launchable,
            'exclusion_reason': _depth_exclusion_reason(
                sightings_with_depth + sightings_without_depth,
                cal_count,
                cal_with_bbox,
                height_ready,
                launchable,
            ),
        })

    mode_cal_count = _depth_mode_cal_count(
        [row['cal_count'] for row in camera_rows]
    )
    cameras_cal_below_mode = 0
    for row in camera_rows:
        below = (
            mode_cal_count is not None
            and row['cal_count'] < mode_cal_count
        )
        row['cal_below_mode'] = below
        if below:
            cameras_cal_below_mode += 1

    cameras_total = len(camera_rows)
    cameras_skipped = cameras_total - cameras_launchable

    sites_map = {}
    for row in camera_rows:
        site_key = row['site'] if row['site'] else '(no site)'
        if site_key not in sites_map:
            sites_map[site_key] = []
        sites_map[site_key].append({
            'name': row['name'],
            'sightings_with_depth': row['sightings_with_depth'],
            'sightings_without_depth': row['sightings_without_depth'],
            'sightings_with_height': row['sightings_with_height'],
            'trap_count': row['trap_count'],
            'cal_count': row['cal_count'],
            'cal_missing_bbox': row['cal_missing_bbox'],
            'cal_with_height': row['cal_with_height'],
            'heights': row['heights'],
            'needs_distance': row['needs_distance'],
            'needs_height': row['needs_height'],
            'cal_below_mode': row['cal_below_mode'],
            'launchable': row['launchable'],
            'exclusion_reason': row['exclusion_reason'],
        })

    sites = []
    for site_name in sorted(sites_map.keys()):
        cameras = sorted(sites_map[site_name], key=lambda c: c['name'].lower())
        sites.append({'site': site_name, 'cameras': cameras})

    return {
        'summary': {
            'cameras_launchable': cameras_launchable,
            'cameras_skipped': cameras_skipped,
            'cameras_total': cameras_total,
            'cal_images_missing_bbox': cal_images_missing_bbox,
            'mode_cal_count': mode_cal_count,
            'cameras_cal_below_mode': cameras_cal_below_mode,
        },
        'sites': sites,
    }




def launch_depth_estimation(survey_id, task_ids, species_list):
    '''
    Enqueues depth_estimate Celery tasks for each cameragroup that has calibration images
    and trap detections for the given task(s) and species.

    Only relevant detections (rDets: non-static, not ignored, above detector
    confidence) are sent. A detection is included when it has no distance, or
    when the camera has a usable calibration height and the detection is
    missing shoulder height or back length. A stored 0 counts as filled.
    Trap detections are split into batches of at most Config.DEPTH_TRAP_BATCH_SIZE (default 2000)
    per Celery task; calibration items are included on every batch for the same cameragroup.
    The depth worker downloads/infers trap images in chunks of
    Config.DEPTH_TRAP_DOWNLOAD_CHUNK_SIZE (default 200), keeping calibration staged for the
    whole Celery job and deleting local trap frames between chunks.

    Returns:
        dict with keys: launched, skipped, jobs, errors
    '''
    launched = []
    skipped = []
    jobs = []
    errors = []

    cameragroups = (
        db.session.query(Cameragroup.id, Cameragroup.name, Cameragroup.scale_factor)
        .join(CalibrationImage, CalibrationImage.cameragroup_id == Cameragroup.id)
        .join(Camera, Camera.cameragroup_id == Cameragroup.id)
        .join(Trapgroup, Trapgroup.id == Camera.trapgroup_id)
        .filter(Trapgroup.survey_id == survey_id)
        .distinct()
        .all()
    )

    for cg_id, cg_name, scale_factor in cameragroups:
        cal_rows = (
            db.session.query(CalibrationImage)
            .filter(CalibrationImage.cameragroup_id == cg_id)
            .order_by(CalibrationImage.distance)
            .all()
        )

        calibration_items = [{
            'image_path': cal.filename,
            'known_distance': cal.distance,
            'height': cal.height,
            'bbox': {
                'top': cal.top,
                'left': cal.left,
                'bottom': cal.bottom,
                'right': cal.right,
            },
        } for cal in cal_rows
          if cal.distance is not None
          and _calibration_image_has_bbox(cal)]

        height_ready = any(
            item.get('height') is not None and float(item['height']) > 0
            for item in calibration_items
        )
        no_keypoints = ~Detection.pose_keypoints.any()
        height_work = and_(
            no_keypoints,
            or_(
                Detection.shoulder_height == None,
                Detection.back_length == None,
                Detection.tail_height == None,
            ),
        )
        work_filter = Detection.distance == None
        if height_ready:
            work_filter = or_(Detection.distance == None, height_work)
        det_rows = (
            _depth_matching_detection_query(survey_id, cg_id, task_ids, species_list)
            .filter(work_filter)
            .with_entities(
                Detection.id,
                Detection.left,
                Detection.right,
                Detection.top,
                Detection.bottom,
                Image.filename,
                Camera.path,
                Detection.flank,
                Detection.distance,
                Detection.shoulder_height,
                Detection.back_length,
                Detection.tail_height,
                Detection.pose_keypoints.any(),
            )
            .distinct()
            .all()
        )

        if not det_rows:
            skipped.append({
                'cameragroup_id': cg_id,
                'name': cg_name,
                'reason': 'nothing_to_estimate',
            })
            continue

        if not calibration_items:
            skipped.append({
                'cameragroup_id': cg_id,
                'name': cg_name,
                'reason': 'no_calibration_with_bbox',
            })
            continue

        trap_items = []
        for d in det_rows:
            if _detection_has_bbox(d[1], d[2], d[3], d[4]):
                splits = d[6].split('/')
                splits[0] = splits[0] + '-comp'
                comp_cam_path = '/'.join(splits)
                trap_items.append({
                    'detection_id': d[0],
                    'image_path': comp_cam_path + '/' + d[5],
                    'bbox': {
                        'left': d[1],
                        'right': d[2],
                        'top': d[3],
                        'bottom': d[4],
                    },
                    'flank': d[7] if d[7] in ('L', 'R', 'A') else None,
                    'known_distance': d[8],
                    'known_shoulder_height': d[9],
                    'known_back_length': d[10],
                    'known_tail_height': d[11],
                    'has_keypoints': bool(d[12]),
                })

        if not trap_items:
            skipped.append({
                'cameragroup_id': cg_id,
                'name': cg_name,
                'reason': 'no_trap_detections_with_bbox',
            })
            continue

        trap_batches = list(chunker(trap_items, Config.DEPTH_TRAP_BATCH_SIZE))
        batch_count = len(trap_batches)
        try:
            for batch_index, trap_batch in enumerate(trap_batches, start=1):
                # Dispatched here rather than by wait_for_jobs so that depth work
                # overlaps with preparing remaining cameragroups
                kwargs = {
                    'cameragroup_id': cg_id,
                    'cam_name': cg_name,
                    'calibration_items': calibration_items,
                    'trap_items': trap_batch,
                    'sourceBucket': Config.BUCKET,
                    'external': False,
                    'survey_id': survey_id,
                    'batch_index': batch_index,
                    'batch_count': batch_count,
                    'scale_factor': None if scale_factor is None else float(scale_factor),
                }
                async_result = depth_estimate.apply_async(kwargs=kwargs, queue='depth')
                jobs.append({
                    'task': depth_estimate,
                    'kwargs': kwargs,
                    'queue': 'depth',
                    'result': async_result,
                })
                launched.append({
                    'cameragroup_id': cg_id,
                    'name': cg_name,
                    'trap_count': len(trap_batch),
                    'trap_count_total': len(trap_items),
                    'cal_count': len(calibration_items),
                    'batch_index': batch_index,
                    'batch_count': batch_count,
                    'celery_task_id': async_result.id,
                })
        except Exception:
            app.logger.info(traceback.format_exc())
            errors.append({'cameragroup_id': cg_id, 'name': cg_name})

    return {
        'launched': launched,
        'skipped': skipped,
        'jobs': jobs,
        'errors': errors,
    }

def apply_depth_estimation_results(results):
    '''
    Persist depth worker output.

    Worker returns detection payloads plus an optional '_job' entry:
        {
          '_job': {'cameragroup_id', 'scale_factor', 'scale_factor_computed'},
          str(detection_id): {
            'distance', 'error', 'flank', 'shoulder_height', 'back_length', 'tail_height',
            'keypoints': [{'name', 'x', 'y', 'score'}],
          },
        }
    Distances are metres. Shoulder/tail height and back length are centimetres.
    Keypoints with source user or user_edited are left unchanged, and a
    measurement that depends on one of those points is not overwritten.
    pose_checked is left false.
    '''
    if not results:
        return 0

    from depthworker.height import VITPOSE_SOURCE

    job = results.get('_job') if isinstance(results, dict) else None
    if (
        isinstance(job, dict)
        and job.get('scale_factor_computed')
        and job.get('scale_factor') is not None
        and job.get('cameragroup_id') is not None
    ):
        cameragroup = db.session.query(Cameragroup).get(int(job['cameragroup_id']))
        if cameragroup is not None and cameragroup.scale_factor is None:
            cameragroup.scale_factor = float(job['scale_factor'])

    updates = {}
    for det_id_str, payload in results.items():
        if det_id_str == '_job' or not isinstance(payload, dict) or payload.get('error'):
            continue
        distance = payload.get('distance')
        if distance is None:
            continue
        updates[int(det_id_str)] = payload

    if not updates:
        return 0

    detections = db.session.query(Detection).filter(Detection.id.in_(list(updates.keys()))).all()

    updated = 0
    for detection in detections:
        payload = updates.get(detection.id)
        if payload is None:
            continue
        if payload.get('distance_computed', True) and payload.get('distance') is not None:
            detection.distance = float(payload['distance'])
        if payload.get('flank') in ('L', 'R', 'A') and detection.flank is None:
            detection.flank = payload['flank']

        existing = {kp.name: kp for kp in detection.pose_keypoints}
        protected = set(
            name for name, kp in existing.items()
            if kp.source in ('user', 'user_edited')
        )
        for point in payload.get('keypoints') or []:
            name = point.get('name')
            if not name or name in protected:
                continue
            try:
                x = float(point['x'])
                y = float(point['y'])
            except (TypeError, ValueError, KeyError):
                continue
            score = point.get('score')
            row = existing.get(name)
            if row is None:
                row = PoseKeypoint(detection_id=detection.id, name=name)
                db.session.add(row)
                existing[name] = row
            row.x = x
            row.y = y
            row.score = None if score is None else float(score)
            row.source = VITPOSE_SOURCE

        shoulder_names = set(payload.get('shoulder_keypoints') or [])
        if 'shoulder_height' in payload and payload.get('shoulder_height') is not None and not (protected & shoulder_names):
            new_shoulder = float(payload['shoulder_height'])
            # 0 is reserved for an explicit unusable mark. A failed measurement stays null.
            if detection.shoulder_height is None and new_shoulder > 0:
                detection.shoulder_height = new_shoulder
        back_names = set(payload.get('back_keypoints') or [])
        if 'back_length' in payload and payload.get('back_length') is not None and not (protected & back_names):
            new_back = float(payload['back_length'])
            if detection.back_length is None and new_back > 0:
                detection.back_length = new_back
        tail_names = set(payload.get('tail_keypoints') or [])
        if 'tail_height' in payload and payload.get('tail_height') is not None and not (protected & tail_names):
            new_tail = float(payload['tail_height'])
            if detection.tail_height is None and new_tail > 0:
                detection.tail_height = new_tail
        updated += 1

    return updated

@celery.task(bind=True, max_retries=2, ignore_result=True)
def run_depth_estimation(self, survey_id, task_ids, species_list):
    '''
    Orchestrates depth estimation for a survey:
      1. Mark survey Processing
      2. Enqueue one depth_estimate job per cameragroup (depth queue)
      3. Wait for each job, persist Detection.distance
      4. Refresh cached task/label statuses
      5. Mark survey Ready and clear redis args only after all work succeeds

    On failure, survey stays Processing and depth_estimation_{survey_id} remains
    in redis for debugging (same pattern as edit_survey).
    '''

    try:
        survey = db.session.query(Survey).get(survey_id)
        if not survey:
            app.logger.info('run_depth_estimation: survey {} not found'.format(survey_id))
            return False
        survey.status = 'Processing'
        db.session.commit()
        launch_summary = launch_depth_estimation(survey_id, task_ids, species_list)
        total_updated = 0
        batch_failures = 0
        jobs = launch_summary.get('jobs') or []
        if jobs:
            app.logger.info('Waiting for depth estimation jobs to complete, jobs: {}'.format(len(jobs)))
            for job, response in wait_for_jobs(jobs):
                if response is None:
                    batch_failures += 1
                    app.logger.info(
                        'Depth batch failed for cameragroup {} batch {}/{}'.format(
                            job['kwargs'].get('cameragroup_id'),
                            job['kwargs'].get('batch_index'),
                            job['kwargs'].get('batch_count'),
                        )
                    )
                    continue
                total_updated += apply_depth_estimation_results(response)
                db.session.commit()
                if Config.DEBUGGING: app.logger.info('Depth estimation job completed for cameragroup {} batch {}/{}'.format(job['kwargs'].get('cameragroup_id'),job['kwargs'].get('batch_index'), job['kwargs'].get('batch_count')))
            app.logger.info('Depth estimation jobs completed')
        launch_errors = len(launch_summary.get('errors') or [])
        if batch_failures or launch_errors:
            app.logger.info(
                'Depth estimation did not complete cleanly for survey {}: '
                '{} batch failure(s), {} launch error(s), {} detection(s) updated. '
                'Leaving survey Processing and keeping depth_estimation_{} in redis.'.format(
                    survey_id,
                    batch_failures,
                    launch_errors,
                    total_updated,
                    survey_id,
                )
            )
            return False

        for task_id in (task_ids or []):
            updateAllStatuses(task_id=task_id)
        survey = db.session.query(Survey).get(survey_id)
        if survey:
            survey.status = 'Ready'
            db.session.commit()
        GLOBALS.redisClient.delete('depth_estimation_{}'.format(survey_id))
        app.logger.info(
            'Depth estimation finished for survey {}: {} job(s), {} detection(s) updated, {} skipped, {} error(s)'.format(
                survey_id,
                len(launch_summary['launched']),
                total_updated,
                len(launch_summary['skipped']),
                len(launch_summary['errors']),
            )
        )
    except Exception as exc:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')
        self.retry(exc=exc, countdown=retryTime(self.request.retries))

    finally:
        db.session.remove()
    return True




def pack_embedding(floats):
    '''Pack a list/iterable of floats into float32 bytes for DetectionEmbedding.embedding.'''
    return array.array('f', floats).tobytes()


def unpack_embedding(blob):
    '''Unpack DetectionEmbedding.embedding bytes into a float32 numpy array.'''
    return numpy.frombuffer(blob, dtype=numpy.float32)

def normalize_id_algorithm(algorithm):
    '''Normalize calc/UI/Label algorithm names to hotspotster|miewid|heuristic|None.'''
    if algorithm is None:
        return None
    if algorithm in ('none', 'heuristic'):
        return 'heuristic'
    return algorithm

def detsim_source_for_algorithm(algorithm):
    '''DetSimilarity.source for an algorithm, or None if that algo does not persist DetSims (heuristic).'''
    algo = normalize_id_algorithm(algorithm)
    if algo is None:
        return None
    return Config.ID_DETSIM_SOURCES.get(algo)

def embedding_source_for_algorithm(algorithm):
    '''DetectionEmbedding.source for an algorithm, or None if it does not use embeddings.'''
    algo = normalize_id_algorithm(algorithm)
    if algo is None:
        return None
    return Config.ID_EMBEDDING_SOURCES.get(algo)


def process_detections_for_individual_id(task_ids,species,pose_only=False):
    '''
    Task for processing detections for individual ID purposes. This task is used to segment images and perform pose estimation. It is also used
    to add the images to the Hotspotter (wbia db) database and calcualte the keypoints for the detections to be used in the similarity calculation.

        Parameters:
            task_id (int): The task for which the detections are being processed
            species (str): The species for which the individual ID is being performed
            pose_only (bool): If True, only the pose is calculated
    '''

    try:

        app.logger.info('Process detections for individual ID for task_ids: {}, species: {}'.format(task_ids,species))
        starttime = time.time()

        data = rDets(db.session.query(Detection.id,Detection.left,Detection.right,Detection.top,Detection.bottom,Image.id,Image.filename,Camera.path,Detection.flank)\
                            .join(Image,Detection.image_id==Image.id)\
                            .join(Camera,Image.camera_id==Camera.id)\
                            .join(Labelgroup,Labelgroup.detection_id==Detection.id)\
                            .join(Task,Labelgroup.task_id==Task.id)\
                            .join(Label,Labelgroup.labels)\
                            .filter(Task.id.in_(task_ids))\
                            .filter(Label.description==species))
        
        if pose_only:
            data = data.filter(Detection.flank==None)
        else:
            data = data.filter(or_(Detection.aid==None,Detection.flank==None))

        data = data.distinct().all()

        det_data = []
        for d in data:
            det_data.append({
                'detection_id': d[0],
                'image_id': d[5],
                'bbox': {
                    'left': d[1],
                    'right': d[2],
                    'top': d[3],
                    'bottom': d[4]
                },
                'image_path': d[7] + '/' + d[6],
                'flank': d[8]
            })

        jobs = []
        for batch in chunker(det_data,500):
            jobs.append({'task': segment_and_pose, 'kwargs': {'batch': batch, 'sourceBucket': Config.BUCKET, 'species': species, 'pose_only':pose_only}, 'queue': 'similarity', 'options': {'routing_key': 'similarity.segment_and_pose'}})

        aid_list = []
        app.logger.info('Waiting for segment and pose processing to complete')
        if jobs:
            db.session.remove()
            for job, response in wait_for_jobs(jobs):
                if response is None: continue
                if Config.DEBUGGING: print('Processed segment and pose for batch {}'.format(job['kwargs']['batch'][0]))
                try:
                    detections = db.session.query(Detection).filter(Detection.id.in_(response.keys())).all()
                    for detection in detections:
                        try:
                            if detection.flank is None:
                                detection.flank = response[str(detection.id)]['flank']
                            if not pose_only:
                                detection.aid = response[str(detection.id)]['aid']
                                aid_list.append(detection.aid)

                        except Exception:
                            app.logger.info(' ')
                            app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
                            app.logger.info(traceback.format_exc())
                            app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
                            app.logger.info(' ')

                except Exception:
                    app.logger.info(' ')
                    app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
                    app.logger.info(traceback.format_exc())
                    app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
                    app.logger.info(' ')

        db.session.commit()
        app.logger.info('Segment and pose processing completed')

        if aid_list: 
            # Remove aids from delete_aid_list (safety check)
            for aid in aid_list: GLOBALS.redisClient.lrem('delete_aid_list', 0, aid)

        app.logger.info('Finished processing detections for individual ID in {}s'.format(time.time()-starttime))

    except Exception:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')

    return True


def process_detections_for_miewid(task_ids, species, embedding_source=None):
    '''
    Enqueue miewid_prepare for detections missing an embedding for embedding_source.
    Writes Detection.flank and DetectionEmbedding from the Celery results.

        Parameters:
            task_ids (list): Task IDs whose detections should be prepared
            species (str): Species label description
            embedding_source (str): DetectionEmbedding source (defaults to the MiewID source)
    '''

    try:
        if embedding_source is None:
            embedding_source = embedding_source_for_algorithm('miewid')
        app.logger.info(
            'Process detections for MiewID for task_ids: {}, species: {}, source: {}'.format(
                task_ids, species, embedding_source
            )
        )
        starttime = time.time()

        embedded_ids = db.session.query(DetectionEmbedding.detection_id)\
            .filter(DetectionEmbedding.source == embedding_source)
        data = rDets(db.session.query(
                Detection.id, Detection.left, Detection.right, Detection.top, Detection.bottom,
                Image.id, Image.filename, Camera.path, Detection.flank
            )\
            .join(Image, Detection.image_id == Image.id)\
            .join(Camera, Image.camera_id == Camera.id)\
            .join(Labelgroup, Labelgroup.detection_id == Detection.id)\
            .join(Task, Labelgroup.task_id == Task.id)\
            .join(Label, Labelgroup.labels)\
            .filter(Task.id.in_(task_ids))\
            .filter(Label.description == species)\
            .filter(~Detection.id.in_(embedded_ids)))\
            .distinct().all()

        det_data = []
        for d in data:
            det_data.append({
                'detection_id': d[0],
                'image_id': d[5],
                'bbox': {
                    'left': d[1],
                    'right': d[2],
                    'top': d[3],
                    'bottom': d[4],
                },
                'image_path': d[7] + '/' + d[6],
                'flank': d[8],
            })

        jobs = []
        for batch in chunker(det_data, 500):
            jobs.append({
                'task': miewid_prepare,
                'kwargs': {
                    'batch': batch,
                    'sourceBucket': Config.BUCKET,
                    'species': species,
                },
                'queue': 'miewid',
                'options': {'routing_key': 'miewid.prepare'},
            })

        app.logger.info('Waiting for miewid_prepare ({} detections, {} jobs)'.format(len(det_data), len(jobs)))
        if jobs:
            db.session.remove()
            for job, response in wait_for_jobs(jobs):
                if response is None:
                    continue
                if Config.DEBUGGING:
                    print('Processed miewid_prepare for batch {}'.format(job['kwargs']['batch'][0]))
                try:
                    det_ids = [int(k) for k in response.keys()]
                    detections = db.session.query(Detection).filter(Detection.id.in_(det_ids)).all()
                    for detection in detections:
                        try:
                            item = response[str(detection.id)]
                            if detection.flank is None:
                                detection.flank = item['flank']
                            emb_bytes = pack_embedding(item['embedding'])
                            existing = db.session.query(DetectionEmbedding).get((detection.id, embedding_source))
                            if existing is None:
                                db.session.add(DetectionEmbedding(
                                    detection_id=detection.id,
                                    source=embedding_source,
                                    embedding=emb_bytes,
                                    dim=len(item['embedding']),
                                ))
                            else:
                                existing.embedding = emb_bytes
                                existing.dim = len(item['embedding'])
                        except Exception:
                            app.logger.info(' ')
                            app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
                            app.logger.info(traceback.format_exc())
                            app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
                            app.logger.info(' ')
                except Exception:
                    app.logger.info(' ')
                    app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
                    app.logger.info(traceback.format_exc())
                    app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
                    app.logger.info(' ')

        db.session.commit()
        app.logger.info('Finished MiewID prepare in {}s'.format(time.time() - starttime))

    except Exception:
        app.logger.info(' ')
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(traceback.format_exc())
        app.logger.info('!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!')
        app.logger.info(' ')

    return True

def generateUniqueName(task_id,species,name_type):
    '''Returns a unique name for an individual of the type requested for the specified task and species.'''

    task = db.session.query(Task).get(task_id)

    if name_type == 'w':
        check = 1
        while check != 0:
            name = random.choice(Config.COLOURS) + ' ' + random.choice(Config.ADJECTIVES) + ' ' + random.choice(Config.NOUNS)
            check = db.session.query(Individual)\
                        .filter(Individual.name==name)\
                        .filter(Individual.species==species)\
                        .filter(Individual.tasks.contains(task))\
                        .count()
    else:
        if task.current_name:
            name = str(int(task.current_name)+1)
        else:
            count = db.session.query(Individual)\
                            .filter(Individual.species==species)\
                            .filter(Individual.tasks.contains(task))\
                            .order_by(desc(cast(Individual.name, sa.Integer)))\
                            .first()
            if count and count.name.isnumeric():
                name = str(int(count.name)+1)
            else:
                name = '1'
        task.current_name = name
        db.session.commit()
    return name

def calculate_individual_best_detection(individual_ids):
    '''Heuristic to calculate the best detection for an individual.'''

    best_detections = {}
    scores = {}
    det_data = {}

    detections = rDets(db.session.query(
        Individual.id,
        Detection.id,
        Detection.score,
        Detection.top,
        Detection.bottom,
        Detection.left,
        Detection.right,
        Detection.flank,
        Image.corrected_timestamp,
        Image.filename,
        Camera.path
    )\
    .join(Detection, Individual.detections)\
    .join(Image, Detection.image)\
    .join(Camera, Image.camera)\
    .filter(Individual.id.in_(individual_ids)))\
    .distinct().all()

    for d in detections:
        individual_id, det_id, raw_score, top, bottom, left, right, flank, timestamp, filename, path = d
        # Calculate scores
        if individual_id not in scores:
            scores[individual_id] = {}
            det_data[individual_id] = {}
        scores[individual_id][det_id] = calculate_detection_score(raw_score,top,bottom,left,right,flank,timestamp)
        det_data[individual_id][det_id] = {
            'det_id': det_id,
            'filename': filename,
            'path': path,
            'top': top,
            'bottom': bottom,
            'left': left,
            'right': right
        }

    # Find the best detection for each individual
    for individual_id in individual_ids:
        score = scores.get(individual_id, None)
        if score:
            best_detection = max(score, key=score.get)
            best_detections[individual_id] = det_data[individual_id][best_detection]
        else:
            best_detections[individual_id] = None

    return best_detections

def calculate_detection_score(raw_score,top,bottom,left,right,flank,timestamp):
    '''Calculates the detection score based on the given parameters.'''

    final_score = 0

    weights = {
        'det_score': 0.5,
        'timestamp_score': 0.05,
        'uncut_score': 0.1,
        'size_score': 0.2,
        'flank_score': 0.05,
        'aspect_ratio_score': 0.1
    }

    # Check all valid values (not none)
    if raw_score is None or top is None or bottom is None or left is None or right is None:
        return 0

    # Timestamp score (daylight hours favorable)
    timestamp_score = 1.0 if timestamp and 6 < timestamp.hour < 18 else 0.5

    # Uncut score (not cut off)
    uncut_score = 1 - sum([
        0.25 if top < 0.01 else 0,
        0.25 if bottom > 0.95 else 0,  # Threshold lower due to info bar usually being at the bottom
        0.25 if left < 0.01 else 0,
        0.25 if right > 0.99 else 0,
    ])

    # Size score (area of detection)
    size_score = max((bottom - top) * (right - left), 0)
    # Penalize too large and too small detections
    if size_score < 0.1 or size_score > 0.6:
        size_score = size_score * 0.5
        # If the uncut score is very low penalize the size score even more
        if uncut_score <= 0.5:
            size_score = size_score * 0.5

    # Flank score (ambiguous flank less favorable)
    flank_score = 0.5 if flank and flank == 'A' else 1.0

    # Aspect ratio score (favorable aspect ratio)
    width = right - left
    height = bottom - top
    if width and height:
        aspect_ratio = width / height
        aspect_ratio_score = 1.0 if 1 <= aspect_ratio <= 2.25 else 0.5
    else:
        aspect_ratio_score = 0.5

    # Calculate final score
    final_score = (
        raw_score * weights['det_score'] +
        timestamp_score * weights['timestamp_score'] +
        uncut_score * weights['uncut_score'] +
        size_score * weights['size_score'] +
        flank_score * weights['flank_score'] +
        aspect_ratio_score * weights['aspect_ratio_score']
    )

    return final_score


def find_first_file(bucket, prefix):
    """
    Recursively find a representative file under prefix for folder-level UI.
    Skips calibration folders (soft match: name contains the keyword), matching
    browser upload which excludes calibration paths when picking a sample path.
    """

    if not prefix.endswith('/'): prefix += '/'

    response = GLOBALS.s3client.list_objects_v2(
        Bucket=bucket,
        Prefix=prefix,
        Delimiter='/'
    )

    if 'Contents' in response:
        for obj in response['Contents']:
            if obj['Key'] != prefix:  # skip the "folder" itself
                # Only return file if image/video 
                if obj['Key'].lower().endswith(('.jpg', '.jpeg', '.mp4', '.avi', '.mov')):
                    return obj['Key']

    if 'CommonPrefixes' in response:
        cal_kw = (Config.CALIBRATION_FOLDER_KEYWORD or 'calibration').lower()
        for cp in sorted(response['CommonPrefixes'], key=lambda x: x['Prefix']):
            last_seg = cp['Prefix'].rstrip('/').rsplit('/', 1)[-1]
            if cal_kw in last_seg.lower():
                continue
            result = find_first_file(bucket, cp['Prefix'])
            if result:
                return result

    return None

def process_multi_labels(task_id,trapgroup_ids=None):
    ''' Processes multi labels for a given task ID. Based on classification match of label, parent label, child label, or associated label (share a parent). 
        Add any dropped cluster labels to labelgroup with lowest classification score. 
    '''
    starttime=datetime.now()

    translations_dict = {lab[0]: lab[1] for lab in db.session.query(Translation.classification, Translation.label_id)\
                                .filter(Translation.task_id==task_id)\
                                .filter(Translation.label_id!=None)\
                                .filter(Translation.label_id!=GLOBALS.nothing_id)\
                                .filter(Translation.label_id!=GLOBALS.unknown_id)\
                                .distinct().all()}

    labels_dict = {}
    parent_children = {}
    labels = db.session.query(Label).filter(Label.task_id==task_id).distinct().all()    
    labels.extend(db.session.query(Label).filter(Label.id.in_([GLOBALS.vhl_id,GLOBALS.nothing_id,GLOBALS.unknown_id,GLOBALS.knocked_id])).distinct().all())
    for label in labels:
        labels_dict[label.id] = label
        if label.parent_id:
            if label.parent_id not in parent_children:
                parent_children[label.parent_id] = []
            parent_children[label.parent_id].append(label.id)

    label_ids = list(set(translations_dict.values()))
    label_levels = {}
    for label_id in label_ids:
        parent_id = labels_dict[label_id].parent_id
        children_ids = parent_children.get(label_id, [])
        label_levels[label_id] = {'0': [label_id]}
        if children_ids:
            label_levels[label_id]['1'] = children_ids
        if parent_id:
            label_levels[label_id]['2'] = [parent_id]
            label_levels[label_id]['3'] = parent_children.get(parent_id, [])

    lg_label_count_sq = db.session.query(Labelgroup.id.label('lg_id'), func.count(Label.id).label('lg_label_count')) \
                                .join(Label,Labelgroup.labels)\
                                .filter(Labelgroup.task_id==task_id)\
                                .group_by(Labelgroup.id).subquery()

    subq = db.session.query(labelstable.c.cluster_id.label('clusterID'), func.count(distinct(labelstable.c.label_id)).label('labelCount')) \
                                .join(Cluster,Cluster.id==labelstable.c.cluster_id) \
                                .filter(Cluster.task_id==task_id) \
                                .group_by(labelstable.c.cluster_id) \
                                .subquery()

    # Get counts of labels in cluster 
    label_counts = rDets(db.session.query(Cluster.id.label('cluster_id'), Label.id.label('label_id'), func.count(Label.id).label('label_count'))\
                                .join(Image, Cluster.images)\
                                .join(Detection, Detection.image_id == Image.id)\
                                .join(Labelgroup, Labelgroup.detection_id == Detection.id)\
                                .join(Label, Labelgroup.labels)\
                                .join(subq, subq.c.clusterID == Cluster.id)\
                                .join(lg_label_count_sq, lg_label_count_sq.c.lg_id == Labelgroup.id)\
                                .filter(Cluster.task_id == task_id)\
                                .filter(subq.c.labelCount > 1)\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(or_(
                                    Labelgroup.checked == True,
                                    lg_label_count_sq.c.lg_label_count == 1,
                                    Detection.individuals.any()
                                )))\
                                .group_by(Cluster.id, Label.id).subquery()

    
    cluster_label_counts = db.session.query(Cluster.id, Label.id, func.coalesce(label_counts.c.label_count, 0).label('count'))\
                                .join(Label,Cluster.labels)\
                                .join(subq, subq.c.clusterID==Cluster.id)\
                                .outerjoin(label_counts, and_(label_counts.c.cluster_id == Cluster.id, label_counts.c.label_id == Label.id))\
                                .filter(Cluster.task_id==task_id)\
                                .filter(subq.c.labelCount > 1)

    if trapgroup_ids:
        cluster_label_counts = cluster_label_counts.join(Image,Cluster.images).join(Camera, Image.camera).filter(Camera.trapgroup_id.in_(trapgroup_ids))

    cluster_label_counts = cluster_label_counts.distinct().all()

    cluster_counts = {}
    for cluster_id, label_id, count in cluster_label_counts:
        if cluster_id not in cluster_counts:
            cluster_counts[cluster_id]={}
        cluster_counts[cluster_id][label_id] = count


    multi_labelgroups = rDets(db.session.query(Labelgroup,Detection.classification, Detection.class_score, Cluster.id)\
                                .join(Detection)\
                                .join(Image)\
                                .join(Cluster,Image.clusters)\
                                .join(lg_label_count_sq,Labelgroup.id==lg_label_count_sq.c.lg_id)\
                                .join(subq, subq.c.clusterID==Cluster.id)\
                                .options(joinedload(Labelgroup.labels))\
                                .filter(Labelgroup.task_id==task_id)\
                                .filter(Cluster.task_id==task_id)\
                                .filter(Labelgroup.checked==False)\
                                .filter(lg_label_count_sq.c.lg_label_count > 1)\
                                .filter(subq.c.labelCount > 1)\
                                .filter(~Detection.individuals.any())\
                                .order_by(Cluster.id, Detection.id))

    if trapgroup_ids:
        multi_labelgroups = multi_labelgroups.join(Camera, Image.camera).filter(Camera.trapgroup_id.in_(trapgroup_ids))

    multi_labelgroups = multi_labelgroups.distinct().all()

    if Config.DEBUGGING: app.logger.info('Multi label groups found: {}'.format(len(multi_labelgroups)))

    data = {}
    for lg, classification, class_score, cluster_id in multi_labelgroups:
        if cluster_id not in data:
            data[cluster_id] = []
        data[cluster_id].append({
            'labelgroup': lg,
            'classification': classification,
            'class_score': class_score if class_score else 0,
        })

    # Assign labels
    for cluster_id,labelgroup_data in data.items():
        counts = cluster_counts[cluster_id]
        for lg in labelgroup_data:
            labelgroup = lg['labelgroup']
            classification = lg['classification']
            class_label = labels_dict.get(translations_dict.get(classification))
            chosen_label = None 
            lg_label_ids = set([lab.id for lab in labelgroup.labels])
            if class_label:
                # Get match based on label levels
                # 0. Classification matches label
                # 1. Classification matches a child label
                # 2. Classification matches parent label
                # 3. Classification matches sibling label (shares parent)
                for level_ids in label_levels.get(class_label.id, {}).values():
                    chosen_label = next((labels_dict.get(lab_id) for lab_id in level_ids if lab_id in lg_label_ids), None)
                    if chosen_label:
                        break

            # if not chosen_label:
            #     # 4. Majority label only if not all counts are equal
            #     if len(set(counts.values())) > 1:
            #         maj_id = max(counts.items(), key=lambda x: x[1])[0]
            #         if maj_id and maj_id in lg_label_ids:
            #             chosen_label = labels_dict.get(maj_id)

            if chosen_label:
                labelgroup.labels = [chosen_label]

            for lab in labelgroup.labels:
                counts[lab.id] = counts.get(lab.id, 0) + 1

        # Check for any dropped cluster labels (cluster counts still 0) and then add dropped label to labelgroup with lowest class score
        for label_id, count in counts.items():
            if count == 0:
                dropped_label = labels_dict.get(label_id)
                lowest_class_score_lg = min(labelgroup_data, key=lambda x: x['class_score'], default=None)
                if lowest_class_score_lg:
                    if dropped_label not in lowest_class_score_lg['labelgroup'].labels: lowest_class_score_lg['labelgroup'].labels.append(dropped_label)
                else:
                    if dropped_label not in labelgroup_data[-1]['labelgroup'].labels: labelgroup_data[-1]['labelgroup'].labels.append(dropped_label)
                counts[label_id] = 1
                
        
    db.session.commit()

    app.logger.info('Multi labels processed in: {}'.format(datetime.now() - starttime))

    return True

def update_individuals_primary_dets(task_ids=[],species=None,individual_ids=None):
    '''Finds the best detection for each individual and sets it as the primary detections.'''

    app.logger.info('Updating primary detections for individuals:')
    if individual_ids:
        app.logger.info('Individual IDs: '+str(individual_ids))
    else:
        app.logger.info('Task IDs: '+str(task_ids))
    start = time.time()

    scores = {}
    user_selected_dets = {}

    data = rDets(db.session.query(
        Individual,
        Detection,
        Image.corrected_timestamp
    )\
    .join(Detection,Individual.detections)\
    .join(Image)\
    .filter(Individual.name!='unidentifiable')\
    .filter(Individual.active==True))

    if individual_ids: 
        data = data.filter(Individual.id.in_(individual_ids))
    else:
        data = data.join(Task,Individual.tasks).filter(Task.id.in_(task_ids))

    if species:
        data = data.filter(Individual.species==species)

    data = data.distinct().all()
    
    for individual, det, timestamp in data:
        raw_score = det.score
        top = det.top
        bottom = det.bottom
        left = det.left
        right = det.right
        flank = det.flank
        nr_features = len(det.features)
        is_user_selected_primary = individual.primary_selected and det in individual.primary_detections 
        
        # Calculate scores
        if individual not in scores:
            scores[individual] = {}
        if flank not in scores[individual]:
            scores[individual][flank] = {}
        scores[individual][flank][det] = calculate_detection_score(raw_score,top,bottom,left,right,flank,timestamp)

        # If detection was selected by the user as primary detection, we want the detection to be selected as the best detection
        if is_user_selected_primary:
            scores[individual][flank][det] += 100
            if individual.id not in user_selected_dets:
                user_selected_dets[individual.id] = []
            user_selected_dets[individual.id].append(det.id)

        # If the detection has features, we want to give it a higher score
        if nr_features > 0: scores[individual][flank][det] += (200*nr_features)

    for individual in scores:
        best_dets = []
        if scores[individual]:
            for flank in scores[individual]:
                if flank != 'A': # we do not want a best detection for the ambiguous flank
                    if scores[individual][flank]:
                        best_detection = max(scores[individual][flank], key=scores[individual][flank].get)
                        if best_detection:
                            best_dets.append(best_detection)
        
        if best_dets: 
            best_dets = sorted(best_dets, key=lambda x: scores[individual][x.flank][x], reverse=True) #Order the best_dets by score 
        else: 
            best_dets = [max(scores[individual]['A'], key=scores[individual]['A'].get)] if 'A' in scores[individual] and scores[individual]['A'] else []

        # Check if the individual will still have user_selected primary detections
        if individual.primary_selected:
            selected_dets = user_selected_dets.get(individual.id, [])
            if not any(det.id in selected_dets for det in best_dets):
                individual.primary_selected = False
              
        individual.primary_detections = best_dets

        
    db.session.commit()

    app.logger.info('Finished updating primary detections for individuals in '+str(round(time.time()-start,2))+' seconds')

    return True

def update_duplicate_individual_names(area_id):
    '''Updates the names of individuals in a specific area to ensure uniqueness.'''
    if not area_id: return True

    dup_names = [r[0] for r in db.session.query(Individual.name)\
                                .join(Task, Individual.tasks)\
                                .join(Survey)\
                                .filter(Survey.area_id==area_id)\
                                .filter(Individual.name.like('% (%)'))\
                                .distinct().all()]

    individuals_sq = db.session.query(Individual.id)\
                                .join(Task,Individual.tasks)\
                                .join(Survey)\
                                .filter(Survey.area_id==area_id)\
                                .filter(Individual.active==True)\
                                .filter(Individual.name!='unidentifiable')\
                                .distinct().subquery()

    duplicate_individuals_sq = db.session.query(
                                    Individual.id,
                                    Individual.name,
                                    func.row_number().over(
                                        partition_by=[Individual.species, Individual.name],
                                        order_by=Individual.id
                                    ).label("rn")
                                )\
                                .join(individuals_sq, Individual.id == individuals_sq.c.id)\
                                .subquery()

    duplicate_individuals = db.session.query(Individual,duplicate_individuals_sq.c.rn)\
                                        .join(duplicate_individuals_sq, Individual.id == duplicate_individuals_sq.c.id)\
                                        .filter(duplicate_individuals_sq.c.rn > 1)\
                                        .distinct().all()

    for individual, rn in duplicate_individuals:
        new_name = f"{individual.name} ({rn})"
        while new_name in dup_names:
            rn += 1
            new_name = f"{individual.name} ({rn})"
        individual.name = new_name
        dup_names.append(individual.name)
    
    db.session.commit()

    return True

def crop_image_to_individual(detection_id,image_path,bbox_dict,min_size=200):
    '''Crops an image based on the bounding box provided.'''
    try:
        with tempfile.NamedTemporaryFile(delete=True, suffix='.JPG') as temp_file:
            print(f'Downloading {image_path} from S3')
            try:
                GLOBALS.s3client.download_file(Bucket=Config.BUCKET, Key=image_path, Filename=temp_file.name)
            except Exception as e:
                print(f'Error downloading {image_path} from S3: {e}')
                return

            image = pilImage.open(temp_file.name)
            image_data = numpy.array(image)
            h, w = image_data.shape[:2]

            x1 = max(0, min(1, bbox_dict['left']))
            x2 = max(0, min(1, bbox_dict['right']))
            y1 = max(0, min(1, bbox_dict['top']))
            y2 = max(0, min(1, bbox_dict['bottom']))

            box_x1 = int(x1 * w)
            box_x2 = int(x2 * w)
            box_y1 = int(y1 * h)
            box_y2 = int(y2 * h)

            aspect_ratio = w / h

            box_width = box_x2 - box_x1
            box_height = box_y2 - box_y1
            box_center_x = (box_x1 + box_x2) // 2
            box_center_y = (box_y1 + box_y2) // 2

            box_width = max(box_width, min_size)
            box_height = max(box_height, min_size)

            if box_width / box_height > aspect_ratio:
                new_height = int(box_width / aspect_ratio)
                new_width = box_width
            else:
                new_width = int(box_height * aspect_ratio)
                new_height = box_height

            new_x1 = box_center_x - new_width // 2
            new_x2 = box_center_x + new_width // 2
            new_y1 = box_center_y - new_height // 2
            new_y2 = box_center_y + new_height // 2

            if new_x1 < 0:
                new_x2 += -new_x1
                new_x1 = 0
            if new_x2 > w:
                new_x1 -= (new_x2 - w)
                new_x2 = w
            if new_y1 < 0:
                new_y2 += -new_y1
                new_y1 = 0
            if new_y2 > h:
                new_y1 -= (new_y2 - h)
                new_y2 = h

            new_x1 = max(0, new_x1)
            new_x2 = min(w, new_x2)
            new_y1 = max(0, new_y1)
            new_y2 = min(h, new_y2)

            cropped_image = image.crop((new_x1, new_y1, new_x2, new_y2))

            with tempfile.NamedTemporaryFile(delete=False, suffix='.JPG') as cropped_temp_file:
                cropped_image.save(cropped_temp_file.name)
                cropped_temp_file.flush()
                splits = image_path.split('/')
                if splits[0][-5:] == '-comp':
                    crop_image_path = splits[0] + '/' + splits[1] + '/_crops_/' + str(detection_id) + '.JPG'
                else:
                    crop_image_path = splits[0] + '-comp' + '/' + splits[1] +'/_crops_/' + str(detection_id) + '.JPG'
                print(f'Uploading cropped image to S3: {crop_image_path}')
                try:
                    GLOBALS.s3client.upload_file(Bucket=Config.BUCKET, Key=crop_image_path, Filename=cropped_temp_file.name)
                except Exception as e:
                    print(f'Error uploading cropped image to S3: {e}')
    except Exception as e:
        app.logger.info(f'Error cropping image for detection {detection_id}: {e}')

    return True

def get_all_keys(d):
    '''Returns all the keys in a nested dictionary.'''
    keys = []
    for k, v in d.items():
        keys.append(k)
        if isinstance(v, dict):
            keys.extend(get_all_keys(v))
    return keys

def get_changed_clusters(task_id,trapgroup_id,starting_last_cluster_id):
    '''
        Compares the newly-generated clusters of the specified task and trapgroup against the old clusters they replace, and returns the IDs of the
        new clusters whose image composition has changed. Must be called after clustering, but before the old clusters have been deleted.
    '''
    downLabel = db.session.query(Label).get(GLOBALS.knocked_id)
    knockedImagesSQ = db.session.query(Image.id.label('image_id'),Labelgroup.id.label('labelgroup_id'))\
                        .join(Detection,Detection.image_id==Image.id)\
                        .join(Labelgroup)\
                        .filter(Labelgroup.task_id==task_id)\
                        .filter(Labelgroup.labels.contains(downLabel))\
                        .subquery()

    newSQ = db.session.query(
                            Cluster.id.label('cluster_id'),
                            Image.id.label('image_id')
                        )\
                        .join(Image,Cluster.images)\
                        .join(Camera)\
                        .outerjoin(knockedImagesSQ,knockedImagesSQ.c.image_id==Image.id)\
                        .filter(Cluster.task_id==task_id)\
                        .filter(Cluster.id>starting_last_cluster_id)\
                        .filter(Camera.trapgroup_id==trapgroup_id)\
                        .filter(knockedImagesSQ.c.labelgroup_id==None)\
                        .subquery()

    oldClusterSQ = db.session.query(Cluster.id.label('cluster_id'))\
                        .join(Image,Cluster.images)\
                        .join(Camera)\
                        .outerjoin(knockedImagesSQ,knockedImagesSQ.c.image_id==Image.id)\
                        .filter(Cluster.task_id==task_id)\
                        .filter(Cluster.id<=starting_last_cluster_id)\
                        .filter(Camera.trapgroup_id==trapgroup_id)\
                        .filter(knockedImagesSQ.c.labelgroup_id==None)\
                        .distinct().subquery()

    # An interrupted run can leave more than one generation of old clusters on an image. The oldest is the one the labels were assigned against,
    # which matches the convention the clustering functions use when carrying cluster info forward.
    oldSQ = db.session.query(
                            images.c.cluster_id.label('cluster_id'),
                            images.c.image_id.label('image_id'),
                            func.row_number().over(
                                partition_by=images.c.image_id,
                                order_by=images.c.cluster_id
                            ).label('row_number')
                        )\
                        .join(oldClusterSQ,oldClusterSQ.c.cluster_id==images.c.cluster_id)\
                        .outerjoin(knockedImagesSQ,knockedImagesSQ.c.image_id==images.c.image_id)\
                        .filter(knockedImagesSQ.c.labelgroup_id==None)\
                        .subquery()

    oldSizeSQ = db.session.query(
                            oldSQ.c.cluster_id.label('cluster_id'),
                            func.count(oldSQ.c.image_id).label('image_count')
                        )\
                        .filter(oldSQ.c.row_number==1)\
                        .group_by(oldSQ.c.cluster_id)\
                        .subquery()

    # A cluster is unchanged if every one of its images came from the same single old cluster, and that old cluster held nothing else
    # Conditions in query that indicate a change:
    # 1. Gained images from a different old cluster (more than one old cluster id)
    # 2. Lost images (the image count of the old cluster is not the same as the image count of the new cluster)
    # 3. Gained images from nowhere (image does not have old cluster so the join would include NULLs and the count will skip the NULLs) ** this should not really happen
    changed_clusters = [r[0] for r in db.session.query(newSQ.c.cluster_id)\
                        .outerjoin(oldSQ,and_(oldSQ.c.image_id==newSQ.c.image_id,oldSQ.c.row_number==1))\
                        .outerjoin(oldSizeSQ,oldSizeSQ.c.cluster_id==oldSQ.c.cluster_id)\
                        .group_by(newSQ.c.cluster_id)\
                        .having(or_(
                            func.count(distinct(oldSQ.c.cluster_id))!=1,
                            func.max(oldSizeSQ.c.image_count)!=func.count(newSQ.c.image_id),
                            func.count(oldSQ.c.image_id)!=func.count(newSQ.c.image_id)
                        ))\
                        .all()]

    return changed_clusters

def drop_changed_cluster_labels(task_id,cluster_ids):
    '''
        Drops the labels of the unchecked labelgroups from the specified changed clusters as well as remove their user_id and timestamp if they do not contain a checked labelgroup with labels.
    '''
    for chunk in chunker(cluster_ids,1000):
        checkedClusterSQ = db.session.query(Cluster.id)\
                            .join(Image,Cluster.images)\
                            .join(Detection)\
                            .join(Labelgroup)\
                            .filter(Cluster.id.in_(chunk))\
                            .filter(Labelgroup.task_id==task_id)\
                            .filter(Labelgroup.checked==True)\
                            .filter(Labelgroup.labels.any())\
                            .distinct().subquery()

        uc = db.session.query(Cluster)\
                            .filter(Cluster.id.in_(chunk))\
                            .filter(~Cluster.id.in_(select(checkedClusterSQ.c.id)))\
                            .filter(Cluster.user_id!=None)\
                            .update({Cluster.user_id: None, Cluster.timestamp: None}, synchronize_session=False)

        labelgroupSQ = db.session.query(Labelgroup.id)\
                            .join(Detection)\
                            .join(Image)\
                            .join(Cluster,Image.clusters)\
                            .filter(Cluster.id.in_(chunk))\
                            .filter(Labelgroup.task_id==task_id)\
                            .filter(Labelgroup.checked==False)\
                            .filter(Labelgroup.labels.any())\
                            .distinct().subquery()

        lgl = db.session.query(detectionLabels).filter(detectionLabels.c.labelgroup_id.in_(select(labelgroupSQ.c.id))).delete(synchronize_session=False)

        db.session.commit()
        if Config.DEBUGGING: app.logger.info('Reset {} clusters, and deleted {} labelgroup labels'.format(uc,lgl))
        
    return True

def known_task_ids(queues):
    '''
    Returns the ids of every task Celery still knows about - waiting in a queue, prefetched by a worker,
    or currently running. Returns None if the cluster could not be reached, in which case no task may be
    assumed lost.
    '''
    # kombu suffixes the queue key for non-default priorities
    PRIORITY_SUFFIXES = ['', '\x06\x163', '\x06\x166', '\x06\x169']

    try:
        known = set()

        for queue in queues:
            for suffix in PRIORITY_SUFFIXES:
                for message in GLOBALS.redisClient.lrange(queue + suffix, 0, -1):
                    try:
                        known.add(json.loads(message)['headers']['id'])
                    except Exception:
                        pass

        inspector = celery.control.inspect(timeout=15)
        replies = [inspector.active(), inspector.reserved(), inspector.scheduled()]
        if not any(replies): return None

        for reply in replies:
            if not reply: continue
            for worker_tasks in reply.values():
                for task in worker_tasks:
                    known.add(task['request']['id'] if 'request' in task else task['id'])

        if Config.DEBUGGING: app.logger.info(f'Known tasks: {known}')
        return known

    except Exception:
        # A broker hiccup must not be mistaken for tasks having been lost
        app.logger.info('Could not establish which tasks Celery still knows about: {}'.format(traceback.format_exc()))
        return None

def dispatch_task(job):
    '''Dispatches the task described by a job, returning its AsyncResult.'''
    return job['task'].apply_async(kwargs=job['kwargs'], queue=job['queue'], **job.get('options', {}))

def wait_for_jobs(jobs, poll=30, stall_timeout=1800, max_attempts=3):
    '''
    Dispatches a batch of parallel tasks and yields (job, result) as each completes, so that the caller
    can get back anything else it stored on the job alongside the result. Failed tasks yield a result of
    None. Any task Celery has lost track of is re-submitted, up to max_attempts times.

    NOTE: this is a generator - it must be iterated for any of the work to happen.

    jobs: list of {'task': someCeleryTask, 'kwargs': {...}, 'queue': 'parallel'}, optionally including:
        'options': additional apply_async keyword arguments, such as a routing_key
        'result': an AsyncResult, where the caller has already dispatched the task itself
        any other keys the caller needs back alongside the result
    '''
    outstanding = {}
    for job in jobs:
        job['attempts'] = 1
        if job.get('result') is None: job['result'] = dispatch_task(job)
        outstanding[job['result'].id] = job

    queues = {job['queue'] for job in jobs}
    strikes = {}
    last_progress = time.time()

    while outstanding:
        for task_id in list(outstanding):
            result = AsyncResult(task_id, app=celery)
            if not result.ready(): continue

            job = outstanding.pop(task_id)
            strikes.pop(task_id, None)
            last_progress = time.time()
            if not result.successful():
                app.logger.info('Task {} failed with kwargs {}: {}'.format(job['task'].name, job['kwargs'], result.result))
            try:
                yield job, (result.result if result.successful() else None)
            finally:
                result.forget()

        if not outstanding: break

        if (time.time() - last_progress) > stall_timeout:
            if Config.DEBUGGING: app.logger.info(f'Stall timeout reached: {time.time() - last_progress}')
            last_progress = time.time()
            known = known_task_ids(queues)
            if known is not None:
                for task_id in list(outstanding):
                    if task_id in known:
                        strikes.pop(task_id, None)
                        continue

                    # only act on the second consecutive miss - a task can briefly be off the queue
                    # but not yet reported as running
                    strikes[task_id] = strikes.get(task_id, 0) + 1
                    if Config.DEBUGGING: app.logger.info(f'Strikes for task {task_id}: {strikes[task_id]}')
                    if strikes[task_id] < 2: continue

                    job = outstanding.pop(task_id)
                    strikes.pop(task_id)
                    if job['attempts'] >= max_attempts:
                        raise Exception('Task {} lost {} times with kwargs {}'.format(job['task'].name, job['attempts'], job['kwargs']))
                    job['attempts'] += 1
                    app.logger.info('Re-submitting lost task {} with kwargs {}'.format(job['task'].name, job['kwargs']))
                    discard_task(task_id)
                    job['result'] = dispatch_task(job)
                    outstanding[job['result'].id] = job

        time.sleep(poll)

def discard_task(task_id):
    '''Discards a task from Celery and clears it from the Redis unacked queue.'''
    try:
        celery.control.revoke(task_id, terminate=True)

        tag = None
        for candidate, raw in GLOBALS.redisClient.hscan_iter('unacked'):
            try:
                message = json.loads(raw)[0]
                if isinstance(message, str):
                    message = json.loads(message)
                if message['headers']['id'] == task_id:
                    tag = candidate
                    break
            except Exception:
                continue

        if tag:
            pipe = GLOBALS.redisClient.pipeline()
            pipe.hdel('unacked', tag)
            pipe.zrem('unacked_index', tag)
            pipe.execute()
        else:
            app.logger.info(f'No tag found for task {task_id}')

        AsyncResult(task_id, app=celery).forget()
        app.logger.info(f'Discarded task {task_id}')
        return True
    except Exception:
        app.logger.info(f'Error discarding task {task_id}: {traceback.format_exc()}')
        return False
